-- Lullomi PostgreSQL 增量升级，domains.0004_agent_definition → 0005_personal_discussion。
-- 适用于 0004 全量库，以及 Django 只登记到 0002、后续手动升到 0004 的旧库。
-- 保留原迁移记录。新装或仍由 Django 管理的库请跳过。
-- 停止 API、Worker 等写入并核验备份后，以库所有者在仓库根目录执行一次：
-- psql -X -v ON_ERROR_STOP=1 -f sql/02-upgrade-0004-to-0005.sql
-- 校验现有任务会锁表。前置条件不符、重复执行或旧数据不兼容均整笔回滚。
-- 成功后核对 ck_task_scope 已验证。回退见 deploy/README.md 的已有站点升级说明。
-- 已产生 personal 任务时保留现库，在隔离库用升级前备份和匹配代码恢复。

BEGIN;
SET LOCAL search_path TO pg_catalog;

DO $$
BEGIN
    IF to_regclass('public.django_migrations') IS NULL
       OR to_regclass('lullomi.agent_definition') IS NULL
       OR to_regclass('lullomi.ix_agent_catalog') IS NULL
       OR to_regclass('lullomi.task') IS NULL THEN
        RAISE EXCEPTION '未找到 0004 全量结构，请先核对目标库和版本';
    END IF;
    -- 早期站点手动执行过限流审计和智能体拆分，不能让 Django 重建已有对象。
    IF EXISTS (SELECT 1 FROM public.django_migrations) AND (
        ARRAY(SELECT name::text FROM public.django_migrations WHERE app = 'domains' ORDER BY name)
            <> ARRAY['0001_initial', '0002_rate_limit_bucket']
        OR to_regclass('lullomi.ix_task_event_owner_started') IS NULL
        OR NOT EXISTS (
            SELECT 1 FROM pg_trigger WHERE tgrelid = to_regclass('lullomi.rate_limit_bucket')
                AND tgname = 'stamp_record' AND tgenabled IN ('O', 'A')
        )
        OR NOT EXISTS (
            SELECT 1 FROM pg_constraint WHERE conrelid = to_regclass('lullomi.agent_version')
                AND conname = 'fk_agent_definition' AND convalidated
        )
    ) THEN
        RAISE EXCEPTION '检测到 Django 迁移记录与手动升级基线不符，请核对结构和迁移计划';
    END IF;

    LOCK TABLE lullomi.task IN ACCESS EXCLUSIVE MODE;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'lullomi.task'::regclass AND conname = 'task_check2'
          AND contype = 'c' AND convalidated
    ) THEN
        RAISE EXCEPTION '缺少 0004 的 task_check2 约束，请核对版本，勿重复升级';
    END IF;
END;
$$;

ALTER TABLE lullomi.task
    DROP CONSTRAINT task_check2,
    ADD CONSTRAINT ck_task_scope CHECK (
        (branch_id IS NOT NULL AND project_id IS NOT NULL AND scope = 'project'
         AND study_id IS NULL AND NOT (kind IN ('study', 'book_discussion')))
        OR (base_revision IS NULL AND branch_id IS NULL AND chapter_id IS NULL
            AND flow_version_id IS NULL AND kind = 'study' AND project_id IS NULL
            AND scope = 'study' AND study_id IS NOT NULL)
        OR (author_confirmed_at IS NOT NULL AND base_revision IS NULL
            AND branch_id IS NULL AND chapter_id IS NULL AND flow_version_id IS NULL
            AND kind = 'book_discussion' AND project_id IS NULL
            AND scope = 'personal' AND study_id IS NULL)
    );
COMMENT ON TABLE lullomi.task IS '作品、拆书与建书前个人对话任务的互斥归属';

COMMIT;
