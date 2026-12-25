# 旧版手动升级库的策划发送冲突

## 目的与范围

SD-19、21、23，后端和 Web 第 1、2、5 批，U02、P04。新书对话发送返回 409，页面提示检查名称或邮箱。本机日志两次发送失败，站点结构只读核对发现任务表仍是 0004 的 task_check2。早期由 Django 初始化到 0002，库中已有后续限流与智能体对象。初版增量只允许空迁移历史，会误拒这类已转手动维护的库。

- 修订本轮尚未发布的 0004 → 0005 增量的前置判断，兼容已手工应用 0003、0004 且历史只到 0002 的库，保留迁移登记。更新 README.md 数据库记录、部署和验收说明。目标仍为 0005，最新全量和正式迁移不变。无新增结构、种子或额外升级步骤。
- 策划入队遇到旧归属约束时明确提示升级，区分其他冲突。保留授权、未发送输入与幂等保护，不自动重发、建书或修改站点结构。W1～W5 不变。

## 验收条件

1. 合成旧版库复现 409，旧约束阻断时无任务、回执或模型调用。修复后提示升级，其他冲突不误报，账号注册仍能提示重名。
2. 在独立库验证初始全量、历史手动升级、普通 Django 管理、缺失结构、重复执行和回退。升级后同一问题可以发送并追问，最终确认才建书，升级不改历史记录和业务数据。
3. 不在实际站点运行测试或调用真实模型。服务启停需单独授权，数据库升级需先备份并核验成功。

## 实施与验证

2026-12-25。旧归属要求必须有作品和分支或拆书，个人任务无法入队。[策划接口](../../../apps/lullomi-server/domains/discussions.py)只在 PostgreSQL 报出指定表、旧归属检查约束时返回 `409 discussion_upgrade_required`，其余冲突沿用原契约。[Web](../../../apps/lullomi-web/src/shared/http.ts)仅注册时把冲突映射为名称或邮箱提示。数据库变更说明见[根目录记录](../../../README.md#数据库变更记录)。

- CHAT-409 合成请求。修复前[旧约束用例](../../../apps/lullomi-server/tests/test_discussions.py)得到 `conflict`，[页面错误映射](../../../apps/lullomi-web/tests/http.test.ts)得到注册提示。修复后 `python -m pytest -q tests/test_discussions.py tests/test_contract.py tests/test_planning.py` 23 项通过。`python -m pytest -q --tb=short --show-capture=no` 471 项通过。Ruff 检查与格式、`python manage.py check` 和 `makemigrations --check --dry-run` 通过。沿用通用错误响应，OpenAPI 字段无变化。
- UP-LEGACY，隔离 PostgreSQL 16.2。`python manage.py migrate` 后迁回 `domains 0002`，在此临时库执行历史 05、06 对照重现旧库结构。初版增量报迁移历史非空。修订[增量 02](../../../sql/02-upgrade-0004-to-0005.sql)后，普通库所有者以 `psql -X -v ON_ERROR_STOP=1 -f` 对两种手动库执行升级、[回退](../../../deploy/README.md#回退数据库版本-0005)和再升级。前后 `pg_dump --data-only` 比较一致，原业务迁移记录分别为 2 和 0 条。`pg_dump --schema-only -n lullomi -n public -O -x` 去会话随机标识后与全量同版一致，回退与旧版一致。两库 03 约束验证均为 101 表。README 版本查询同样通过。缺失限流索引、缺少智能体表、正常登记到 0004 或 0005、重复升级、旧数据冲突和已有个人任务反迁均拒绝。
- CHAT-LEGACY，Django 测试客户端和模拟模型在两种手动升级库均通过两轮对话与最终确认。`npm test` 38 项、`npm run build` 含类型检查通过。独立 ASGI、Worker 和回环模型下 `npm run test:e2e -- e2e/model.spec.ts -g 策划对话` 7 项通过。另用 Chrome 在仍为 0004 的隔离库发送，确认提示需要升级、问题保留、零策划外发。应用增量后同页主动重发一次，收到一次回复，未提前建书。
- 用户明确授权本次短暂停站、备份、核验、升级和恢复服务。实际 PostgreSQL 17 站点先核对旧约束、已有结构和迁移登记，确认没有运行或排队任务。预构建后通过原生进程管理停站，执行 `python manage.py site_backup` 和 `site_backup --verify`，核对附件与转储校验和、`pg_restore --list` 以及整份归档解码。通过项目 Psycopg 执行增量 02，以等效单事务包裹脚本主体并在提交前核对约束、注释和原业务迁移登记。启动新版后再次只读核对 `ck_task_scope` 已验证，Web 页面、存活、就绪与 Worker 均正常。停站约 11 秒，未在实际站点代发对话或运行测试。

## 风险与回退

实际站点继续按手动方式升级，保留原业务迁移记录，不能直接切换到自动迁移。升级前备份已核验，本次未执行实际恢复或真实模型调用。若需降级，停写后按[部署说明](../../../deploy/README.md#回退数据库版本-0005)检查个人任务，无个人任务才可恢复旧约束并回到对应版本。已有个人任务时保留现库，在隔离环境用升级前恢复点与匹配代码核对再切换。
