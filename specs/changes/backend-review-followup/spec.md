# 后端专项复审的四项修订

## 范围和依据

2026-12-23，基于 b821393 工作区及[上轮整改](../backend-review-regression/spec.md)。按复审正文处理四项，关联第 1、2、3、4、5 批 SD-05、07、12、16、17、22、23、25、27、33，W2-07 和 W3-11，U07、U17、A03、A06、A07、A10、G06。按[已确认决策 §9](../../../doc/Lullomi-开发前决策记录.md)保留定稿并允许独立补提取。恢复结论沿用上轮边界。

## 映射与验收

- 模型响应在结束状态、工具或正文校验前收集可用计量字段。合成截断响应 120 / 30 Token、USD 0.015 只计一次，保持 failed 或 uncertain，不执行工具、不自动重发。覆盖 Worker 和连接测试，缺价时保留未知。
- 单常驻 Worker 的 8 个槽位由 4 名作者各占 2 个。满载轮询只更新队首原因 worker_limit，不额外领取、创建租约或消费有效派发项。释放后仍受站点与作者限制。
- 普通定稿和合并定稿共用提取回执。满 20 项时保留定稿、冻结提取依据，创建 failed 的 extract 任务及通知，回执带 extraction_task_id 和可选 extraction_error。缺口不新增 Outbox，不占排队额度。显式提交和 retry_node 仍超限返回 429，释放后按原任务独立补排。核对同键、异键重复、撤权、撤销和换版。未开启或无模型不派发。同步 OpenAPI、生成类型及任务中心原因提示。
- 作品与拆书任务控制统一先锁有效作者再锁任务，与管理员停用顺序一致。重放成功回执不受后续满额影响，停用后拒绝。补双连接交错回归。

## 验证与回退

仅修改应用、测试、契约和说明，复用已有任务、事件、通知、逐章状态和用量字段，不涉及数据库结构、迁移或 SQL 执行。按用户要求不连接数据库、不重复执行 05。先运行离线失败用例，数据库集成只收集。回退时同步还原本次涉及的 API、Worker、生成类型与提示。已记录的失败提取可通过原任务入口重试。详细证据见[验证记录](../../../doc/15-后端实现与验证记录.md)。

### 2026-12-23 结果

- [专项复审离线验证](../../../doc/15-后端实现与验证记录.md#2026-12-23-专项复审离线验证)列出实际命令、输入、失败与复测。87 项后端离线用例、29 项 Web 单测、Web 类型检查、Ruff、编译、Django check、OpenAPI 比对和 `git diff --check` 通过。部署检查仍有 W004、W008。408 项仅为后端收集数。
- `apps/lullomi-server/` 下的 `adapters/provider.py`、`worker/engine.py` 和 `domains/connections.py` 统一保留响应中已知的计量字段。额外读取的非 200 错误体仅处理不超过 64 KiB 的 JSON，解析失败沿用原状态。成功与失败均按每次调用计量。流中断不改为可自动重试。
- `domains/management/commands/worker.py` 与引擎通过 `can_start` 区分本地槽位和站点额度。`domains/api.py`、`memory.py`、`tasks.py`、`studies.py` 复用提取任务及控制入口。仅获授权的自动提取在满额时创建失败任务，显式排队失败仍不创建任务。旧回执无新增字段，历史上已漏建的提取不会追溯派发。
- `common/contract.py`、`common/projections.py`、`doc/api/openapi-v1.json`、Web 的 `src/shared/api.d.ts` 和 `src/features/library/TaskCenter.vue` 同步回执和提示。测试位于 `tests/test_review_followup.py`、`test_review_controls.py`、`test_agent.py`、`test_provider.py` 和 `test_candidate_merge.py`。同步后端 README、设计 03、04、05、验收 11 和交接 14～16。
- 未接触数据库、真实模型或部署。双连接锁竞争、4 位作者占满 8 槽、两种定稿满额后独立补排与统计落库仍待隔离环境实测。保持交接清单中的全量回归未勾选状态。
