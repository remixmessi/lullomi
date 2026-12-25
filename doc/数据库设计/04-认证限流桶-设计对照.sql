-- 仅用于独立设计库对照，不用于部署。
-- 适用版本：Lullomi v1 schema，正式部署由 Django migration 0002 执行。
-- 前置条件：空闲的迁移事务，已应用 domains.0001_initial。
-- 正向操作：限流键仅保存哈希；窗口时间用于过期清理。
BEGIN;
CREATE TABLE lullomi.rate_limit_bucket (
    key text PRIMARY KEY,
    window_start timestamptz NOT NULL,
    attempts integer NOT NULL CHECK (attempts > 0)
);
CREATE INDEX rate_limit_bucket_window_idx ON lullomi.rate_limit_bucket (window_start);
COMMIT;
-- 执行后检查：SELECT count(*) FROM lullomi.rate_limit_bucket; 预期为 0。
-- 幂等要求：仅在 0002 未应用且表不存在时执行。
-- 回退：确认无运行中的 API 后执行 DROP TABLE lullomi.rate_limit_bucket;
