-- 正向迁移。由调用方开启事务并暂停写入。
SET LOCAL lullomi.actor_id = '00000000-0000-4000-8000-000000000001';
LOCK TABLE lullomi.agent_version, lullomi.author_preference IN SHARE ROW EXCLUSIVE MODE;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM lullomi.agent_version GROUP BY definition_id
               HAVING count(DISTINCT owner_id) > 1 OR count(DISTINCT project_id) > 1
                  OR (count(project_id) > 0 AND count(project_id) < count(*))) THEN
        RAISE EXCEPTION '同一智能体定义存在多个作者或作用域' USING ERRCODE = '23514';
    END IF;
    IF EXISTS (SELECT 1 FROM lullomi.agent_version v
               WHERE jsonb_typeof(v.definition) IS DISTINCT FROM 'object'
                  OR jsonb_typeof(v.definition->'prompt') IS DISTINCT FROM 'string'
                  OR (v.definition ? 'model_profile_id' AND NOT EXISTS (
                        SELECT 1 FROM lullomi.model_profile p WHERE p.owner_id=v.owner_id
                        AND p.id=(v.definition->>'model_profile_id')::uuid))) THEN
        RAISE EXCEPTION '历史智能体配置或模型归属无效' USING ERRCODE = '23514';
    END IF;
END;
$$;

CREATE TABLE lullomi.agent_definition (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    created_by uuid NOT NULL REFERENCES lullomi.account(id),
    updated_by uuid NOT NULL REFERENCES lullomi.account(id),
    is_enabled boolean NOT NULL DEFAULT true,
    is_deleted boolean NOT NULL DEFAULT false,
    deleted_at timestamptz,
    deleted_by uuid REFERENCES lullomi.account(id),
    lock_version bigint NOT NULL DEFAULT 1,
    owner_id uuid NOT NULL REFERENCES lullomi.account(id),
    project_id uuid,
    title text NOT NULL,
    schema_version integer NOT NULL,
    definition jsonb NOT NULL,
    version integer NOT NULL,
    current_version_id uuid NOT NULL,
    is_archived boolean NOT NULL DEFAULT false,
    access_version bigint NOT NULL DEFAULT 1,
    CHECK (lock_version >= 1 AND updated_at >= created_at),
    CHECK ((NOT is_deleted AND deleted_at IS NULL AND deleted_by IS NULL)
        OR (is_deleted AND NOT is_enabled AND deleted_at IS NOT NULL AND deleted_by IS NOT NULL)),
    CONSTRAINT uq_agent_owner_id UNIQUE (owner_id, id),
    CONSTRAINT ck_agent_versions CHECK (access_version > 0 AND schema_version > 0 AND version > 0),
    CONSTRAINT ck_agent_archive CHECK (NOT is_archived OR (NOT is_deleted AND NOT is_enabled)),
    FOREIGN KEY (owner_id, project_id) REFERENCES lullomi.project(owner_id, id),
    CONSTRAINT fk_agent_current FOREIGN KEY (current_version_id) REFERENCES lullomi.agent_version(id)
        DEFERRABLE INITIALLY DEFERRED
);
CREATE INDEX ix_agent_catalog ON lullomi.agent_definition(owner_id, updated_at DESC, id);
COMMENT ON TABLE lullomi.agent_definition IS '智能体当前配置与生命周期';
COMMENT ON COLUMN lullomi.agent_definition.id IS '主键，生成后不可变';
COMMENT ON COLUMN lullomi.agent_definition.created_at IS '创建时间，写入后不可变';
COMMENT ON COLUMN lullomi.agent_definition.updated_at IS '修改时间，每次更新时刷新';
COMMENT ON COLUMN lullomi.agent_definition.created_by IS '创建人，引用账号，写入后不可变';
COMMENT ON COLUMN lullomi.agent_definition.updated_by IS '修改人，引用本次事务的操作者';
COMMENT ON COLUMN lullomi.agent_definition.is_enabled IS '启用标识，停用记录不能参与业务';
COMMENT ON COLUMN lullomi.agent_definition.is_deleted IS '删除标识，回收后为真';
COMMENT ON COLUMN lullomi.agent_definition.deleted_at IS '本次逻辑删除时间，恢复后清空';
COMMENT ON COLUMN lullomi.agent_definition.deleted_by IS '本次删除人，恢复后清空';
COMMENT ON COLUMN lullomi.agent_definition.lock_version IS '并发版本号，每次写入递增';
COMMENT ON COLUMN lullomi.agent_definition.owner_id IS '资料归属账号，与操作者分开';
COMMENT ON COLUMN lullomi.agent_definition.project_id IS '仅在指定作品内可用，空为个人通用';
COMMENT ON COLUMN lullomi.agent_definition.title IS '当前显示名称';
COMMENT ON COLUMN lullomi.agent_definition.schema_version IS '当前配置格式版本';
COMMENT ON COLUMN lullomi.agent_definition.definition IS '完整当前配置，包含提示词及可选模型、技能、工具与资料范围';
COMMENT ON COLUMN lullomi.agent_definition.version IS '当前业务版本号';
COMMENT ON COLUMN lullomi.agent_definition.current_version_id IS '同一智能体的当前完整快照';
COMMENT ON COLUMN lullomi.agent_definition.is_archived IS '归档后停用，回收或恢复时清除';
COMMENT ON COLUMN lullomi.agent_definition.access_version IS '授权代次，撤权后旧任务不能继续';
COMMENT ON TABLE lullomi.agent_version IS '智能体不可改写的配置快照';
COMMENT ON COLUMN lullomi.agent_version.definition_id IS '所属智能体主表标识';
COMMENT ON COLUMN lullomi.agent_version.definition IS '该版本保存时的完整智能体配置';

-- 先回填再安装审计触发器，历史快照与排队任务的授权摘要保持原样。
WITH latest AS (
    SELECT DISTINCT ON (definition_id) * FROM lullomi.agent_version ORDER BY definition_id, version DESC
), first_saved AS (
    SELECT DISTINCT ON (definition_id) definition_id,created_at,created_by
    FROM lullomi.agent_version ORDER BY definition_id,created_at,version
)
INSERT INTO lullomi.agent_definition
    (id, owner_id, project_id, title, schema_version, definition, version, current_version_id,
     created_at, created_by, updated_at, updated_by, is_enabled, is_deleted, deleted_at, deleted_by, is_archived)
SELECT v.definition_id,v.owner_id,v.project_id,v.title,v.schema_version,v.definition,v.version,v.id,
       f.created_at,f.created_by,v.updated_at,v.updated_by,v.is_enabled,v.is_deleted,v.deleted_at,v.deleted_by,
       NOT v.is_enabled AND NOT v.is_deleted AND EXISTS (
           SELECT 1 FROM lullomi.author_preference a WHERE a.owner_id=v.owner_id AND a.is_enabled
           AND NOT a.is_deleted AND a.feature='archived_agent:'||v.definition_id::text)
FROM latest v JOIN first_saved f USING(definition_id);
DELETE FROM lullomi.author_preference a USING lullomi.agent_definition d
WHERE a.owner_id=d.owner_id AND a.feature='archived_agent:'||d.id::text AND NOT a.is_deleted;
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE lullomi.agent_version ADD CONSTRAINT fk_agent_definition
    FOREIGN KEY (owner_id, definition_id) REFERENCES lullomi.agent_definition(owner_id, id);
SET CONSTRAINTS ALL DEFERRED;
CREATE TRIGGER stamp_record BEFORE INSERT OR UPDATE ON lullomi.agent_definition
    FOR EACH ROW EXECUTE FUNCTION lullomi.stamp_record('mutable', 'project');

-- stamp_record 先处理回收引起的停用。普通改名和保存新版不撤销旧绑定。
CREATE FUNCTION lullomi.agent_access() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF NEW.version < OLD.version THEN
        RAISE EXCEPTION '旧配置应另存为新版' USING ERRCODE='23514';
    END IF;
    NEW.access_version := OLD.access_version + (OLD.is_enabled AND NOT NEW.is_enabled)::integer;
    RETURN NEW;
END;
$$;
CREATE TRIGGER update_agent_access BEFORE UPDATE ON lullomi.agent_definition
    FOR EACH ROW EXECUTE FUNCTION lullomi.agent_access();

-- NULL 表示个人作用域，普通复合外键无法校验这一分支。
CREATE FUNCTION lullomi.agent_snapshot_scope() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM lullomi.agent_definition d
                   WHERE d.id=NEW.definition_id AND d.owner_id=NEW.owner_id
                     AND d.project_id IS NOT DISTINCT FROM NEW.project_id AND d.version>=NEW.version) THEN
        RAISE EXCEPTION '智能体版本超出主表范围' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER check_agent_scope BEFORE INSERT ON lullomi.agent_version
    FOR EACH ROW EXECUTE FUNCTION lullomi.agent_snapshot_scope();

-- 主表先写入，随后写入快照。提交时校验最终状态，允许同一事务多次追加或清理。
CREATE FUNCTION lullomi.agent_snapshot_matches() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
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
CREATE CONSTRAINT TRIGGER check_agent_current AFTER INSERT OR UPDATE
    ON lullomi.agent_definition DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    EXECUTE FUNCTION lullomi.agent_snapshot_matches();

-- 反向迁移
SET LOCAL lullomi.actor_id = '00000000-0000-4000-8000-000000000001';
LOCK TABLE lullomi.agent_definition, lullomi.agent_version, lullomi.author_preference IN SHARE ROW EXCLUSIVE MODE;
INSERT INTO lullomi.author_preference(owner_id,feature,value_json)
SELECT owner_id,'archived_agent:'||id::text,'true'::jsonb FROM lullomi.agent_definition WHERE is_archived
ON CONFLICT (owner_id,feature) WHERE NOT is_deleted DO UPDATE SET is_enabled=true,value_json='true'::jsonb;
-- 旧代码通过快照状态和并发版本复核授权。经历撤权的记录也需使旧授权失效。
UPDATE lullomi.agent_version v SET is_deleted=d.is_deleted,
    is_enabled=d.is_enabled AND (v.is_enabled OR d.current_version_id=v.id)
FROM lullomi.agent_definition d WHERE v.definition_id=d.id AND v.owner_id=d.owner_id AND
    (d.access_version>1 OR v.is_deleted<>d.is_deleted OR (NOT d.is_enabled AND v.is_enabled));
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE lullomi.agent_version DROP CONSTRAINT fk_agent_definition;
DROP TRIGGER check_agent_scope ON lullomi.agent_version;
DROP TABLE lullomi.agent_definition;
DROP FUNCTION lullomi.agent_snapshot_matches();
DROP FUNCTION lullomi.agent_snapshot_scope();
DROP FUNCTION lullomi.agent_access();
COMMENT ON TABLE lullomi.agent_version IS '智能体独立版本';
COMMENT ON COLUMN lullomi.agent_version.definition_id IS '跨版本稳定定义标识';
COMMENT ON COLUMN lullomi.agent_version.definition IS '带格式版本的定义与模板';
