# 智能体主表与版本配置拆分

## 目标与范围

按用户要求拆分智能体主表和快照表，落实 SD-24、SD-25，后端第 2、5 批及相关工作流 W1 02、08、14，W2 07，W4 15，W5 19。衔接 AM-1～4、原型 36、37。沿用[上一阶段](../agent-management-optimization/spec.md)的版本、授权、回收、彻底删除、流程与任务历史。现有未提交改动保留。数据库执行由用户负责，验证用例使用合成输入 AD 和 AM。

agent_definition 是主表，直接保存稳定标识、作者、作品、当前显示名、schema_version、完整 definition、当前版本号、当前快照指针、授权代次、归档、启停与回收状态。agent_version 保留每次提交的完整不可变配置，工作流仍引用明确的历史快照。保留版本级有效性以兼容旧绑定与任务授权，生命周期决策以主表为准。当前配置与快照同事务更新，原 prompt、model_profile_id、skill_ids、tools、context_sources 及缺省字段原样保留。旧 API 及个人包仍使用原来的 definition 结构，工作流仍绑定具体版本。原 archived_agent 偏好迁入主表。启停、归档和回收由主表管理，撤权递增 access_version，日常状态切换不批量改写快照。独立的历史版本可用性仅在重新启用时按依赖复核，兼容旧回收记录。引入 Django 0004 和独立 SQL 06，保留已发布迁移及设计基线。同步数据字典、约束验证、设计、运行说明和交付记录。

## 验收条件

- 原定义、版本 ID、作者、作用域、历史版本、可用性、回收与审计信息保持，升级后旧绑定和任务授权不被重置。迁移拒绝非法归属和混合作品，整笔回滚。回退还原旧 JSON 和归档表示，说明新字段的兼容边界。
- 目录从主表分页。创建、追加、历史复制、团队安装与个人包恢复原子建立或更新指针。失效角色不可执行，归档禁止追加，恢复仍停用，旧任务不复活。彻底删除和账号清理安全处理双向关系。
- 合成场景先写断言。空库分别走正式迁移和独立设计脚本，核对字段、注释、默认值、约束、引用、索引和触发器。另测有数据的升级、逆迁移与再升级，以及契约、服务端回归、跨进程与恢复。交付前记录命令、结果、风险和回退步骤。

## AM-2 评审修订

SD-24、SD-25，后端第 2、5 批，W1 02、14，W2 07，W4 15。作品有效时本人已经确认彻底删除，随后回收作品，维护任务仍须锁定同一作者的作品，复核作者确认的审计记录、智能体回收状态、作品范围和时间，清除对应主表、全部快照与绑定映射。流程、任务、候选及其他未确认的角色保留。若先回收作品，仍拒绝发起新的彻底删除。评审修订仅涉及维护查询、回归用例、约束验证脚本和说明，无需新增迁移或执行 SQL。本轮数据库操作由用户手动执行，代码与文档检查离线完成。

## 实施与验证记录

- 本次影响 SD-24、SD-25，后端第 2、5 批及 W1 02/08/14、W2 07、W4 15、W5 19。主表与版本快照分别位于 `agent_definition`、`agent_version`，接口仍返回原 definition 结构，工作流仍引用版本 ID。
- 新增 Django migration `0004_agent_definition` 与迁移 SQL `agent_definition_v4.sql`，独立对照脚本为 `doc/数据库设计/06-智能体主表拆分-执行.sql`。同步数据字典、数据库设计、工作流、安全与验收说明。
- 实际执行 `uv run --locked python -m pytest -q tests/test_agent_definition.py tests/test_agent_management.py`。18 项均因本机 PostgreSQL `localhost:5432` 连接拒绝，在测试库初始化阶段报错，业务断言未执行。
- 用户已反馈手动执行数据库变更，执行路径、目标库和检查输出待核对。空库、历史数据升级、逆迁移再升级、约束行为和 HTTP/Worker 回归仍待实测证据。
- 已确认的决策是保留 `definition` 作为不可变版本快照、工作流继续绑定具体版本。主表字段布局、延迟一致性触发器和历史归档偏好迁移属于实现方案。
- 迁移的触发器行为、旧数据分布与回退兼容性待验证。迁移回退需暂停写入后反向执行 Django migration 0004。反向会将归档状态还原为旧 `author_preference` 标记，并按当前主表状态写回版本可用性。
- 评审修订在 `domains/maintenance.py` 按归属筛选和锁定作品。合成数据回归入口为 `tests/test_agent_management.py::test_purge_confirmed_agent_after_project_is_recycled`。补齐 [约束验证](../../../doc/数据库设计/03-约束验证.sql) 的 0004 断言，保留 v1 检查。
- 本轮离线运行 `ruff check`、`ruff format --check`、`python manage.py check --settings=config.test_settings` 和 `git diff --check`，均通过。核对了约束脚本事务边界、迁移正向 SQL 与 06 的一致性，以及数据字典 JSON。对 `test_agent_management.py`、`test_agent_definition.py`、`test_maintenance.py` 执行 `pytest --collect-only -q`，收集到 38 项。Django 检查和 pytest 收集均阻断数据库连接。业务断言与 SQL 约束脚本由用户在隔离库验证。
- 评审修订可独立回退代码和验证脚本。回退代码前须处理待清理的已确认请求，已物理清除的记录按既有备份恢复流程处理。
- PR 提交前全量 Ruff 检查和 Django 系统检查通过。阻断数据库连接后用 `python manage.py export_contract` 导出临时快照，228 条路径和 279 个操作与仓库快照一致。同一快照经 `openapi-typescript` 生成的类型与仓库一致。Node 24 下 `npm test` 通过 37 项，`npm run build` 通过类型检查及生产构建。未重新运行浏览器联调和数据库测试。
