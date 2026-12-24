# 当前版本全量建库 SQL

## 目的与范围

为原生部署的 PostgreSQL 专用空库提供根目录 `sql/` 下的一次性初始化脚本，更新 README 中停留在 `domains.0003_review_controls` 的手动建库说明。对应后端第 5 批 SD-21、U15、P04。快照覆盖第 0～5 批及当前已落库的工作流能力，包含 0004 对 SD-24、SD-25 相关智能体主表和快照关系的变更。

沿用现有的原生手动 SQL 与 Django 迁移两种管理方式。手动快照以 Django 正式迁移在隔离空库中落地的结构为依据，包含业务与框架结构、服务身份、默认站点策略和 Django 权限元数据。正式迁移、冻结 SQL、既有数据和升级路径保持原样。手动路径按已有约定不写 Django 迁移历史。

## 验收条件

- 一条 `psql` 命令在专用空库内完成初始化，脚本无外部文件依赖。出错整笔回滚，已初始化或存在业务对象的目标库拒绝再次执行。
- 在两个隔离库分别执行正式迁移和全量 SQL，比较类型、默认值、注释、约束、外键、索引、触发器和初始数据，运行现有约束验证。
- README 说明执行前提、核对命令和两种维护方式。数据库设计和交付记录链接快照，已有库升级继续按增量迁移或对应 SQL 执行。
- 按用户补充要求，README 原生部署快速开始优先推荐直接执行全量 SQL，随后列出 Django 迁移备选。此次调整为说明顺序和措辞，无需执行数据库操作。

## 验证记录

- 2026-12-24，基线 `f6c4383`。macOS ARM64、Python 3.13.7、PostgreSQL 16.2。仅使用本机私有 Unix socket、临时数据库和合成站点。基准库执行 `python manage.py migrate --noinput` 和 `python manage.py migrate --plan`，迁移到 `domains.0004_agent_definition` 且无待执行迁移。
- 从基准库运行 `pg_dump --schema-only --no-owner --no-privileges -n lullomi -n public`，保留已预设的 `public` schema，加入空库检查、事务和 `0001_initial` 的种子语句。框架元数据来自 `pg_dump --data-only --no-owner --no-privileges -t public.django_content_type -t public.auth_permission`。
- 手动库使用普通数据库所有者执行 `psql -X -v ON_ERROR_STOP=1 -f sql/01-lullomi-schema.sql` 成功。以相同选项导出结构和框架元数据，两类文件分别经 `cmp` 逐字节一致。业务种子忽略本次写入生成的时间和站点策略 UUID 后一致。手动库迁移表为 0 行。在迁移库和手动库执行 `psql -X -v ON_ERROR_STOP=1 -f 'doc/数据库设计/03-约束验证.sql'`，均成功并返回 `checked_tables=101`。
- 对已初始化库和只含一张 `public.existing_fixture` 合成表的库执行脚本，均被空库检查拒绝。另在隔离空库执行临时副本，在 `COMMIT` 前注入 `SELECT 1/0`，退出后确认无 `lullomi` schema、无业务或框架表。
- 在独立空库执行 `psql -X -v ON_ERROR_STOP=1 -f 'doc/数据库设计/07-全量空库初始化-执行.sql'`，结构转储和约束检查复核通过。README 查询实测为 `101、6、1、1、0、0、0`。启动回环 API，以 `python -m tests.deployment_smoke seed PORT STATE` 和 `python -m tests.deployment_smoke check PORT STATE` 验证了合成账号注册、登录、导入与定稿、原件读取及新增草稿。
- 本次发布的是既有迁移的空库快照。设计和数据字典同步快照入口，正式迁移、冻结 SQL 和现有升级 SQL 无需追加。本轮未验证历史数据升级、逆迁移、其他 PostgreSQL 版本、整站备份恢复或正式部署。失败事务回滚后可在确认仍为空的库重试。已经成功初始化但需要重建时，使用另一个专用空库。已有业务数据使用版本匹配的备份恢复。
- `git diff --check`、新增文件空白检查、README 建库链接与命令的 `sh -n` 检查通过。数据字典与脚本的 101 张业务表表名一致。
- [后端验证记录](../../../doc/15-后端实现与验证记录.md#2026-12-24-当前版空库全量建库)
