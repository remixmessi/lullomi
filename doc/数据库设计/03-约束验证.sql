-- 适用独立 01 设计库、0001 至 0005 迁移库和对应版本的隔离空库快照。合成记录成功时也回滚。
-- 遇到异常应立即停止。交互式客户端里若仍处于失败事务，先执行 ROLLBACK。
BEGIN;
SET LOCAL search_path TO lullomi, pg_catalog;

-- 不依赖抽样，遍历所有实际表，覆盖后来增补的关联表和记录表。
DO $$
DECLARE
    r record;
    fld record;
    total integer := 0;
    mismatch text;
BEGIN
    FOR r IN SELECT c.oid, c.relname FROM pg_class c
             WHERE c.relnamespace = 'lullomi'::regnamespace AND c.relkind IN ('r','p') LOOP
        total := total + 1;
        WITH required(col, typ, mandatory, initial) AS (VALUES
            ('id','uuid',true,'gen_random_uuid()'),
            ('created_at','timestamp with time zone',true,'statement_timestamp()'),
            ('updated_at','timestamp with time zone',true,'statement_timestamp()'),
            ('created_by','uuid',true,NULL), ('updated_by','uuid',true,NULL),
            ('is_enabled','boolean',true,'true'), ('is_deleted','boolean',true,'false'),
            ('deleted_at','timestamp with time zone',false,NULL), ('deleted_by','uuid',false,NULL),
            ('lock_version','bigint',true,'1')
        )
        SELECT string_agg(f.col, ', ') INTO mismatch FROM required f
        LEFT JOIN pg_attribute a ON a.attrelid=r.oid AND a.attname=f.col AND NOT a.attisdropped
        LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
        WHERE a.attnum IS NULL OR format_type(a.atttypid,a.atttypmod) <> f.typ
           OR a.attnotnull <> f.mandatory OR pg_get_expr(d.adbin,d.adrelid) IS DISTINCT FROM f.initial;
        IF mismatch IS NOT NULL THEN RAISE EXCEPTION '%.% 基础字段或默认值异常',r.relname,mismatch; END IF;
        IF NOT EXISTS (SELECT 1 FROM pg_constraint c JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attname='id'
                       WHERE c.conrelid=r.oid AND c.contype='p' AND c.conkey=ARRAY[a.attnum]) THEN
            RAISE EXCEPTION '% 主键不是单一 id',r.relname;
        END IF;
        IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid=r.oid AND tgname='stamp_record'
                       AND tgfoid='lullomi.stamp_record()'::regprocedure AND tgenabled IN ('O','A') AND tgtype=23) THEN
            RAISE EXCEPTION '% 缺少插入及更新触发器',r.relname;
        END IF;
        FOR fld IN SELECT attname,attnum FROM pg_attribute WHERE attrelid=r.oid
                     AND attname IN ('created_by','updated_by','deleted_by') LOOP
            IF NOT EXISTS (SELECT 1 FROM pg_constraint c JOIN pg_attribute a ON a.attrelid=c.confrelid AND a.attname='id'
                           WHERE c.conrelid=r.oid AND c.contype='f' AND c.confrelid='lullomi.account'::regclass
                           AND c.conkey=ARRAY[fld.attnum] AND c.confkey=ARRAY[a.attnum]) THEN
                RAISE EXCEPTION '%.% 缺少操作者外键',r.relname,fld.attname;
            END IF;
        END LOOP;
        IF EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid=r.oid AND attnum>0 AND NOT attisdropped
                   AND col_description(r.oid,attnum) IS NULL) THEN
            RAISE EXCEPTION '% 存在缺少说明的列',r.relname;
        END IF;
    END LOOP;
    IF total - (to_regclass('lullomi.rate_limit_bucket') IS NOT NULL)::integer
             - (to_regclass('lullomi.agent_definition') IS NOT NULL)::integer <> 99 THEN
        RAISE EXCEPTION '除限流表和智能体主表外应有 99 张基线表，实有 % 张总表',total;
    END IF;
    IF to_regclass('lullomi.rate_limit_bucket') IS NOT NULL THEN
        IF to_regclass('lullomi.rate_limit_bucket_window_idx') IS NULL
           OR to_regclass('lullomi.ix_task_event_owner_started') IS NULL THEN
            RAISE EXCEPTION '缺少限流窗口或按作者查询任务启动事件的索引';
        END IF;
    END IF;
    IF to_regclass('lullomi.agent_definition') IS NOT NULL THEN
        IF to_regclass('lullomi.ix_agent_catalog') IS NULL THEN
            RAISE EXCEPTION '缺少智能体目录索引';
        END IF;
        IF EXISTS (
            SELECT 1 FROM agent_definition d LEFT JOIN agent_version v ON v.id=d.current_version_id
            WHERE (d.id,d.owner_id,d.project_id,d.version,d.title,d.schema_version,d.definition)
                IS DISTINCT FROM (v.definition_id,v.owner_id,v.project_id,v.version,v.title,v.schema_version,v.definition)
        ) OR EXISTS (
            SELECT 1 FROM agent_version v LEFT JOIN agent_definition d ON d.id=v.definition_id
            WHERE (v.owner_id,v.project_id) IS DISTINCT FROM (d.owner_id,d.project_id)
                OR v.version>d.version
        ) THEN
            RAISE EXCEPTION '智能体当前配置与最新快照、作者或作用域不一致';
        END IF;
    END IF;
END;
$$;

DO $$
DECLARE
    sys uuid := gen_random_uuid();
    author_a uuid := gen_random_uuid();
    author_b uuid := gen_random_uuid();
    book uuid := gen_random_uuid();
    main uuid := gen_random_uuid();
    other_branch uuid := gen_random_uuid();
    ch1 uuid := gen_random_uuid();
    ch2 uuid := gen_random_uuid();
    rev1 uuid := gen_random_uuid();
    rev2 uuid := gen_random_uuid();
    article uuid := gen_random_uuid();
    source_book uuid := gen_random_uuid();
    edition uuid := gen_random_uuid();
    selected_key uuid := gen_random_uuid();
    excluded_key uuid := gen_random_uuid();
    job uuid := gen_random_uuid();
    run uuid := gen_random_uuid();
    report uuid := gen_random_uuid();
    finding uuid := gen_random_uuid();
    agent_key uuid := gen_random_uuid();
    snapshot_key uuid := gen_random_uuid();
    a asset%ROWTYPE;
BEGIN
    PERFORM set_config('lullomi.actor_id','',true);
    BEGIN
        INSERT INTO account(username,display_name) VALUES ('fixture_missing','未指定');
        RAISE EXCEPTION '未设置操作者仍可写入';
    EXCEPTION WHEN not_null_violation THEN NULL;
    END;
    -- 首个服务身份自引用。之后的每次写入必须附操作者，包括注册、批处理和 Worker。
    PERFORM set_config('lullomi.actor_id',sys::text,true);
    INSERT INTO account(id,username,display_name,account_kind) VALUES (sys,'fixture_system','系统','service');
    IF to_regclass('lullomi.rate_limit_bucket') IS NOT NULL THEN
        INSERT INTO rate_limit_bucket(key,window_start,attempts) VALUES(sys::text,now(),1);
        UPDATE rate_limit_bucket SET attempts=2 WHERE key=sys::text AND lock_version=1;
        IF NOT EXISTS (SELECT 1 FROM rate_limit_bucket WHERE key=sys::text AND created_by=sys
                         AND updated_by=sys AND attempts=2 AND lock_version=2) THEN
            RAISE EXCEPTION '限流计数或审计异常';
        END IF;
        BEGIN
            INSERT INTO rate_limit_bucket(key,window_start,attempts) VALUES(sys::text,now(),1);
            RAISE EXCEPTION '限流键重复未拒绝';
        EXCEPTION WHEN unique_violation THEN NULL;
        END;
        BEGIN
            UPDATE rate_limit_bucket SET attempts=0 WHERE key=sys::text;
            RAISE EXCEPTION '限流零计数未拒绝';
        EXCEPTION WHEN check_violation THEN NULL;
        END;
    END IF;
    INSERT INTO account(id,username,display_name) VALUES
        (author_a,'fixture_a','作者甲'),(author_b,'fixture_b','作者乙');
    PERFORM set_config('lullomi.actor_id',author_a::text,true);
    INSERT INTO asset(id,owner_id,title,kind,body,checksum,tags,created_by,updated_by)
        VALUES (article,author_a,'笔记','note','示例句子','demo','[]',author_b,author_b) RETURNING * INTO a;
    IF a.created_by<>author_a OR a.updated_by<>author_a OR a.created_at<>a.updated_at OR a.lock_version<>1
       OR NOT a.is_enabled OR a.is_deleted THEN RAISE EXCEPTION '首次写入未按真实身份盖章'; END IF;
    BEGIN
        UPDATE asset SET created_by=author_b WHERE id=article;
        RAISE EXCEPTION '创建人被篡改';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    PERFORM set_config('lullomi.actor_id',sys::text,true);
    UPDATE asset SET title='重新索引',updated_by=author_b WHERE id=article AND lock_version=1 RETURNING * INTO a;
    IF NOT FOUND OR a.owner_id<>author_a OR a.created_by<>author_a OR a.updated_by<>sys OR a.lock_version<>2
       THEN RAISE EXCEPTION '后台更新错误改变了归属或版本'; END IF;
    UPDATE asset SET title='旧稿' WHERE id=article AND lock_version=1;
    IF FOUND THEN RAISE EXCEPTION '旧版本更新意外成功'; END IF;
    UPDATE asset SET is_enabled=false WHERE id=article RETURNING * INTO a;
    IF a.is_deleted OR a.deleted_at IS NOT NULL THEN RAISE EXCEPTION '停用误进回收站'; END IF;
    UPDATE asset SET is_deleted=true, is_enabled=true WHERE id=article RETURNING * INTO a;
    IF a.is_enabled OR a.deleted_at IS NULL OR a.deleted_by IS DISTINCT FROM sys THEN RAISE EXCEPTION '删除记录不完整'; END IF;
    PERFORM set_config('lullomi.actor_id',author_a::text,true);
    UPDATE asset SET is_deleted=false WHERE id=article RETURNING * INTO a;
    IF a.is_enabled OR a.deleted_at IS NOT NULL OR a.deleted_by IS NOT NULL OR a.lock_version<>5
       THEN RAISE EXCEPTION '恢复后残留删除信息或误启用'; END IF;
    UPDATE asset SET is_enabled=true WHERE id=article;
    INSERT INTO project(id,owner_id,title,main_branch_id,status) VALUES(book,author_a,'样书',main,'writing');
    INSERT INTO branch(id,owner_id,project_id,name) VALUES(main,author_a,book,'主线'),(other_branch,author_a,book,'对照');
    IF to_regclass('lullomi.agent_definition') IS NOT NULL THEN
        INSERT INTO agent_definition(id,owner_id,title,schema_version,definition,version,current_version_id)
            VALUES(agent_key,author_a,'校读',1,'{"prompt":"检查句式"}',1,snapshot_key);
        BEGIN
            INSERT INTO agent_version(id,owner_id,definition_id,project_id,version,title,schema_version,definition)
                VALUES(snapshot_key,author_a,agent_key,book,1,'校读',1,'{"prompt":"检查句式"}');
            RAISE EXCEPTION '个人智能体接受了作品专用快照';
        EXCEPTION WHEN check_violation THEN NULL;
        END;
        INSERT INTO agent_version(id,owner_id,definition_id,version,title,schema_version,definition)
            VALUES(snapshot_key,author_a,agent_key,1,'校读',1,'{"prompt":"检查句式"}');
        BEGIN
            UPDATE agent_version SET definition='{"prompt":"改写快照"}' WHERE id=snapshot_key;
            RAISE EXCEPTION '智能体快照可原地改写';
        EXCEPTION WHEN check_violation THEN NULL;
        END;
        BEGIN
            UPDATE agent_definition SET definition='{"prompt":"越过快照"}' WHERE id=agent_key;
            SET CONSTRAINTS ALL IMMEDIATE;
            RAISE EXCEPTION '智能体主表接受了不一致的当前配置';
        EXCEPTION WHEN check_violation THEN NULL;
        END;
        UPDATE agent_definition SET is_deleted=true WHERE id=agent_key;
        IF NOT EXISTS (SELECT 1 FROM agent_definition WHERE id=agent_key AND NOT is_enabled
                       AND is_deleted AND deleted_by=author_a AND access_version=2) THEN
            RAISE EXCEPTION '智能体回收状态或授权代次异常';
        END IF;
    END IF;
    INSERT INTO chapter(id,owner_id,project_id,branch_id,title,sort_key)
        VALUES (ch1,author_a,book,main,'重名章',1),(ch2,author_a,book,main,'重名章',2);
    INSERT INTO revision(id,owner_id,project_id,branch_id,chapter_id,seq,content_json,plain_text,schema_version,checksum,origin,word_count)
        VALUES (rev1,author_a,book,main,ch1,1,'{}','甲',1,'a','manual',1),
               (rev2,author_a,book,main,ch2,1,'{}','乙',1,'b','manual',1);
    INSERT INTO chapter_head(owner_id,project_id,branch_id,chapter_id,draft_id)
        VALUES(author_a,book,main,ch1,rev1),(author_a,book,main,ch2,rev2);
    BEGIN
        UPDATE chapter_head SET final_id=rev2 WHERE chapter_id=ch1;
        RAISE EXCEPTION '错误接受其他章节定稿';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        UPDATE revision SET plain_text='改写旧稿' WHERE id=rev1;
        RAISE EXCEPTION '原稿被原地改写';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO release_slot(owner_id,project_id,branch_id,chapter_id,queue_version,position,kind)
        VALUES(author_a,book,other_branch,ch1,1,1,'body');
        RAISE EXCEPTION '错误引用其他分支的章节';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO resource_grant(owner_id,project_id,asset_id) VALUES(author_b,book,article);
        RAISE EXCEPTION '跨账号素材授权未拒绝';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    INSERT INTO resource_grant(owner_id,project_id,asset_id) VALUES(author_a,book,article);
    UPDATE resource_grant SET is_deleted=true WHERE project_id=book AND asset_id=article;
    INSERT INTO resource_grant(owner_id,project_id,asset_id) VALUES(author_a,book,article);
    BEGIN
        UPDATE resource_grant SET is_deleted=false WHERE project_id=book AND asset_id=article AND is_deleted;
        RAISE EXCEPTION '恢复时允许了重复授权';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    INSERT INTO offline_chapter(owner_id,project_id,branch_id,client_chapter_id,chapter_id,operation_id)
        VALUES(author_a,book,main,article,ch1,gen_random_uuid());
    UPDATE offline_chapter SET is_deleted=true WHERE client_chapter_id=article;
    BEGIN
        INSERT INTO offline_chapter(owner_id,project_id,branch_id,client_chapter_id,chapter_id,operation_id)
            VALUES(author_a,book,main,article,ch2,gen_random_uuid());
        RAISE EXCEPTION '离线重放重复建章';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    INSERT INTO study(id,owner_id,title,status) VALUES(source_book,author_a,'参考书','ready');
    INSERT INTO study_version(id,owner_id,study_id,version,manifest_hash,source_status)
        VALUES(edition,author_a,source_book,1,'fixture','missing');
    INSERT INTO study_chapter(owner_id,study_id,version_id,chapter_key,ordinal,title,checksum)
        VALUES(author_a,source_book,edition,selected_key,1,'甲','a'),(author_a,source_book,edition,excluded_key,2,'乙','b');
    BEGIN
        INSERT INTO task(owner_id,scope,project_id,branch_id,study_id,kind,idempotency_key,request_hash,status,input_refs,available_at)
        VALUES(author_a,'study',book,main,source_book,'study','both','a','queued','{}',now());
        RAISE EXCEPTION '任务混用了作品和参考书';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO task(owner_id,scope,project_id,branch_id,kind,idempotency_key,request_hash,status,input_refs,available_at)
        VALUES(author_a,'project',book,main,'write','bad','a','queued','{}',now());
        RAISE EXCEPTION '未授权指定章节就可生成';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='lullomi.task'::regclass AND conname='ck_task_scope') THEN
        INSERT INTO task(owner_id,scope,kind,author_confirmed_at,idempotency_key,request_hash,status,input_refs,available_at)
            VALUES(author_a,'personal','book_discussion',now(),'chat','a','queued','{}',now());
        BEGIN
            INSERT INTO task(owner_id,scope,kind,idempotency_key,request_hash,status,input_refs,available_at)
                VALUES(author_a,'personal','book_discussion','unconfirmed','a','queued','{}',now());
            RAISE EXCEPTION '未确认即可个人对话';
        EXCEPTION WHEN check_violation THEN NULL;
        END;
        BEGIN
            INSERT INTO task(owner_id,scope,kind,author_confirmed_at,project_id,branch_id,idempotency_key,request_hash,status,input_refs,available_at)
                VALUES(author_a,'personal','book_discussion',now(),book,main,'mixed','a','queued','{}',now());
            RAISE EXCEPTION '个人对话混用了作品';
        EXCEPTION WHEN check_violation THEN NULL;
        END;
    END IF;
    INSERT INTO task(id,owner_id,scope,study_id,kind,idempotency_key,request_hash,status,input_refs,available_at)
        VALUES(job,author_a,'study',source_book,'study','only','a','completed','{}',now());
    INSERT INTO study_run(id,owner_id,study_id,version_id,task_id,scope,dimensions,config_hash)
        VALUES(run,author_a,source_book,edition,job,'selected','[]','demo');
    INSERT INTO study_selection(owner_id,study_id,version_id,run_id,chapter_key) VALUES(author_a,source_book,edition,run,selected_key);
    BEGIN
        INSERT INTO study_item(owner_id,study_id,version_id,run_id,chapter_key,part_no,status)
            VALUES(author_a,source_book,edition,run,excluded_key,1,'completed');
        RAISE EXCEPTION '未选章节进入了分析分片';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    INSERT INTO study_item(owner_id,study_id,version_id,run_id,chapter_key,part_no,status)
        VALUES(author_a,source_book,edition,run,selected_key,1,'running');
    INSERT INTO study_report(id,owner_id,study_id,version_id,run_id,generation,coverage,summary)
        VALUES(report,author_a,source_book,edition,run,1,'{}','示例');
    INSERT INTO study_finding(id,owner_id,study_id,version_id,run_id,report_id,dimension,claim,kind)
        VALUES(finding,author_a,source_book,edition,run,report,'文风','待核对','observation');
    BEGIN
        INSERT INTO study_evidence(owner_id,study_id,version_id,run_id,finding_id,chapter_key,part_no,paragraph_id,range_start,range_end,quote,checksum)
            VALUES(author_a,source_book,edition,run,finding,selected_key,1,article,0,1,'甲','a');
        RAISE EXCEPTION '未完成的分片被用作证据';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    UPDATE study_item SET status='completed' WHERE run_id=run;
    INSERT INTO study_evidence(owner_id,study_id,version_id,run_id,finding_id,chapter_key,part_no,paragraph_id,range_start,range_end,quote,checksum)
        VALUES(author_a,source_book,edition,run,finding,selected_key,1,article,0,1,'甲','a');
END;
$$;
-- 主分支、章节版本指针等延迟外键在回滚前也必须实际检查。
SET CONSTRAINTS ALL IMMEDIATE;
ROLLBACK;
SELECT count(*) AS checked_tables FROM pg_tables WHERE schemaname='lullomi';
