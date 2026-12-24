import uuid

from django.db import migrations, models

# 0002 已有实际表，保留键和计数，只补齐数据库结构与缺失的模型状态。
SQL = """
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
"""
REVERSE = """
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
"""


class Migration(migrations.Migration):
    dependencies = [
        ("domains", "0002_rate_limit_bucket"),
    ]

    state = [
        migrations.CreateModel(
            name="RateLimitBucket",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(editable=False)),
                ("updated_at", models.DateTimeField(editable=False)),
                ("created_by", models.UUIDField(editable=False)),
                ("updated_by", models.UUIDField(editable=False)),
                ("is_enabled", models.BooleanField(default=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("deleted_at", models.DateTimeField(editable=False, null=True)),
                ("deleted_by", models.UUIDField(editable=False, null=True)),
                ("lock_version", models.BigIntegerField(default=1, editable=False)),
                ("key", models.TextField(unique=True)),
                ("window_start", models.DateTimeField()),
                ("attempts", models.IntegerField()),
            ],
            options={
                "db_table": "rate_limit_bucket",
            },
        ),
        migrations.AddIndex(
            model_name="taskevent",
            index=models.Index(
                condition=models.Q(
                    ("is_deleted", False), ("is_enabled", True), ("kind", "started")
                ),
                fields=["owner_id", "-created_at"],
                name="ix_task_event_owner_started",
            ),
        ),
        migrations.AddIndex(
            model_name="ratelimitbucket",
            index=models.Index(fields=["window_start"], name="rate_limit_bucket_window_idx"),
        ),
        migrations.AddConstraint(
            model_name="ratelimitbucket",
            constraint=models.CheckConstraint(
                condition=models.Q(("attempts__gt", 0)), name="rate_limit_bucket_attempts_check"
            ),
        ),
    ]
    operations = [migrations.RunSQL(SQL, REVERSE, state_operations=state)]
