# 智能体管理优化

## 0 范围与契约

按用户确认的五阶段方案实施 SD-24，涉及 SD-05、16、20、23、25、26 与 U07、U12、A05、A10。沿用独立后端与 Web 联调工程。只读参考 OpenClaw 32f5a4c2 的管理面板、配置来源和团队模板。保留单章授权、只读工具、明确确认、终审及原有版本接口。管理页在原智能体入口内按定义浏览，以版本差异和引用影响辅助操作。

1. W1 02、14。新增 GET /agents/catalog，先限定作者与有效作品，再按 definition_id 聚合分页。原 GET /agents 仍按可用版本返回。区分最新版本和节点固定版本，历史只读，从旧版编辑追加到最新，冲突拒绝。
2. W1 02、W2 07、W4 15。独立复制，启停、归档、恢复、删除前核对引用和基准。停用阻断运行，恢复保持停用。保留历史引用、任务、候选和定稿，不级联清理。跨作者及失效父级不可见。重复提交不可重复创建。
3. W3 09、10、12、W4 17、W5 18。预览解释最终模型、权限、工具及依赖，合成输入隔离演算，活动可追溯。查阅、预览和演算不调用真实模型，禁外发和失效绑定拒绝执行，旧请求不得复活。
4. W1 08、W5 19。预置角色及整套流程独立创建。分享包去除私人数据，接收者使用自己的绑定，缺失或越界时拒绝执行。全程不得自动定稿或连章。

## 验证计划

先写成功和拒绝用例，再分阶段实现。合成样本 AM，隔离 PostgreSQL、模拟模型、pytest、契约导出和 Web 类型、单测、构建、浏览器联调分别留证。优先复用已有审计、软删除和版本字段，无结构、迁移或初始化数据变更时不需要数据库执行脚本。实际范围、风险和恢复按最终记录核对。

## 2026-12-24 实施与证据

阶段 0 已按贡献指南核对仓库、既有设计与交接条件，基准为 Lullomi `52e474e3`。外部 OpenClaw 仅作只读参考。阶段 1～4 按上文顺序落地，相关交付记录见[后端](../../../doc/15-后端实现与验证记录.md)和 [Web](../../../doc/17-Web实现与验证记录.md)。

| 阶段 | 主要实现与检查 |
| --- | --- |
| 1 | [目录与版本](../../../apps/lullomi-server/domains/agents.py)、[管理页](../../../apps/lullomi-web/src/features/ai/AgentManager.vue) 和 [版本比较](../../../apps/lullomi-web/src/features/ai/agentManagement.ts)。按定义聚合后分页。历史只读，编辑后追加版本，旧绑定不自动升级 |
| 2 | 同一领域服务处理复制、停用、归档、回收、恢复和启用。[流程](../../../apps/lullomi-server/domains/flows.py)核对角色绑定，[Worker](../../../apps/lullomi-server/worker/engine.py)入队持锁复核。管理操作基准包含版本、状态、问题及引用，任务心跳和进度不使基准失效 |
| 3 | [运行活动](../../../apps/lullomi-web/src/features/ai/AgentActivity.vue)、[写作台](../../../apps/lullomi-web/src/features/ai/Assistant.vue)及[画布](../../../apps/lullomi-web/src/features/ai/Canvas.vue)。合成样本只渲染输入。预览显示模型选择、技能、资料和工具来源。回看不重发 |
| 4 | [角色套件](../../../apps/lullomi-server/domains/agent_templates.py)、[模板页](../../../apps/lullomi-web/src/features/ai/AgentTemplates.vue)、[个人包](../../../apps/lullomi-server/domains/archive.py)。四角色与工作流同事务创建。分享沿用脱敏、审核和重绑，个人包将未携带的角色引用转为待绑定 |

已确认的单章授权、作者采纳和终审、权限撤销及离线手写约束保持不变。本轮实现选择为复用版本可用性和软删除字段，以个人偏好内部键 `archived_agent:<definition_id>` 区分归档与一般停用。个人资料隐藏该键。恢复保持停用。停用期间可追加修复版本，启用只开放依赖有效的版本。个人角色可复制到自己的作品，作品专用角色仅在原书复制。没有变更数据库结构、迁移、初始化、修复或转换数据，不涉及新增 SQL 执行文件或对现有用户数据库执行 SQL。测试只在临时空库应用现有迁移。

### 实测记录

输入代号 AM。下列后端命令在 `apps/lullomi-server` 执行，Web 命令在 `apps/lullomi-web` 执行。临时目录 `$AM` 位于仓库外。使用隔离的 PostgreSQL 16.2 私有套接字和临时文件目录。浏览器连接同源 Uvicorn 和独立 Worker，模型由本机回环替身响应。证据以提交范围内的测试源码及本文记录为准，临时输出不入库。

- [管理专项](../../../apps/lullomi-server/tests/test_agent_management.py)先覆盖成功与拒绝路径。首次后端全量 447 项通过、2 项失败。恢复 pytest 默认登录和注册限额，分享夹具改用本人合成角色并校验角色提示词不外泄，针对失败的两项复测通过。扩展用例发现 UUID 大小写和停用修复问题。校验角色绑定时曾误拦深度超限与输出不明确的草稿，改为在执行前校验这两项。最终 `uv run --locked python -m pytest -q --tb=short --show-capture=no` 通过 452 项，无失败或跳过，含 10 项管理专项。见 `$AM/final-py`。
- `uv run --locked ruff check .`、`uv run --locked ruff format --check .` 通过。使用 `uv run --locked python manage.py` 分别执行 `check`、`makemigrations --check --dry-run`、`migrate --plan`，系统检查无问题、无迁移差异、无待执行迁移。
- `DJANGO_SETTINGS_MODULE=config.test_settings uv run --locked python manage.py export_contract ../../doc/api/openapi-v1.json` 及 Web 的 `npm run api` 更新[快照](../../../doc/api/openapi-v1.json)与[类型](../../../apps/lullomi-web/src/shared/api.d.ts)。再次导出到临时路径，分别用 `cmp` 比对一致。与基准语义对比，新增 6 条路径，原有两项角色写入增加可选幂等头，节点预览扩充字段。合计 228 条路径、279 个操作、364 个模型定义。
- `npm test` 通过 13 个文件共 37 项，包含[差异比较](../../../apps/lullomi-web/tests/agentManagement.test.ts)。`npm run build -- --outDir "$AM/final"` 通过类型检查与生产构建，见 `$AM/final-unit`、`$AM/final-build`。
- 初次 `npm run test:e2e -- --output "$AM/results" e2e/agentManagement.spec.ts e2e/exchange.spec.ts e2e/model.spec.ts` 通过 33 项、失败 2 项。用 `git archive HEAD apps/lullomi-server apps/lullomi-web` 导出临时基准、独立构建后运行原 `e2e/model.spec.ts:77` 与 `e2e/model.spec.ts:239`。两项拆书用例在本次联调和从未修改的 `52e474e3` 导出的隔离副本均失败。`拆书只发送选章` 在刷新后等待“已完成”按钮超时，`逐章先读` 在选择第 1 版报告后未找到“完整覆盖 1 章”。保留原断言及拆书实现，两项单列为已有问题。 见 `$AM/e2e`、`$AM/base-e2e`。
- 增加 390 × 844 视口丢回执重试及停用编辑用例后，`npm run test:e2e -- --output "$AM/final-results" e2e/agentManagement.spec.ts e2e/exchange.spec.ts e2e/model.spec.ts --grep-invert '拆书只发送选章|逐章先读'` 通过 35 项。补充搜索、上游变量和画布跳转后运行 `npm run test:e2e -- --output "$AM/manager-results" e2e/agentManagement.spec.ts`，[管理页](../../../apps/lullomi-web/e2e/agentManagement.spec.ts) 4 项均通过，未重复计数。见 `$AM/final-browser`、`$AM/manager-browser`。

### 兼容性、未验项和回退

原版本列表保留，停用角色不进入选择器。旧流程关联失效时需显式替换。旧客户端不具备恢复入口。单次引用分析扫描作者可见流程及有关任务，重复子流程按深度缓存，超过运行上限的异常图可合并同版本重复引用。未做大规模历史数据压测。浏览器只验证所列范围，真实设备、真实模型、生产部署与生产数据未测。后续单独核对两项拆书界面与断言差异。

如需回退，暂停新任务派发，核对运行中及结果不明的任务，保留角色版本、内置归档标记、历史引用和授权记录。同批回退应用、Worker、Web 与接口快照，旧版只使用当前有效绑定。恢复派发前复核绑定及外发权限，不批量启用旧版本，不重发结果不明的请求。无结构迁移回退。交付检查使用 `git status --short --untracked-files=all`、`git diff --check` 并核对新增文件和文档链接，不提交或推送。

## 智能体界面评审修订

用户截图显示角色为空时仍有整栏筛选，灰白直角分栏和蓝色高亮与 AI 工具其余页面不一致，宽屏下保存操作落到首屏之外。按 SD-24、Web 智能体原型 36、37 和 AM-1～4 重构。保留目录、版本、授权、演算、回看与套件行为。使用项目主题、公共控件和邻近页面的布局习惯。空目录提供可直接选用的预置角色，已有角色时支持查找和配置，窄屏按阅读顺序排列。验证新建、编辑、切换、对比、弹窗、授权联动和窄屏宽度。本次评审修订仅涉及 Web、测试与交付记录，不涉及数据库执行或新增 SQL。

### 界面修订验证

原型 36、37 对应组件为 `AgentManager.vue`、`AgentTemplates.vue`、`Models.vue` 与 `agentManagement.ts`，保持 W1～W5 已有执行契约。移除独立冷灰、蓝色、直角面板和字体覆盖。沿用项目主题，双栏配置与目录详情各自独立，保留版本、授权和引用操作。新建页提供四种预置角色，回到空白或切换模板前核对未保存改动。无模型、无技能时仍可创建角色。现有测试脚本及命令均使用 AM 合成账号。

- 先在原构建运行新增 `e2e/agentManagement.spec.ts --grep '空目录'`，旧表单无命名的角色配置区域，断言失败。首轮重构后相关 8 项通过。追加模板清空、键盘切换、长名称、目录清除筛选和窄屏弹窗验证。最终在 Web 目录运行 `npm test` 通过 37 项，`npm run build -- --outDir "$AM/ui-next"` 通过类型检查及构建。
- 使用同源隔离后端和 Chrome 运行 `npm run test:e2e -- --output "$AM/ui-tests-next" e2e/agentManagement.spec.ts e2e/exchange.spec.ts e2e/model.spec.ts:112`，9 项通过。参见[管理页专项](../../../apps/lullomi-web/e2e/agentManagement.spec.ts)及[Web 记录](../../../doc/17-Web实现与验证记录.md)。临时证据在 `$AM/ui-unit`、`$AM/ui-build`、`$AM/ui-e2e.log` 和 `$AM/ui-captures`，仅保存合成配置页面供核对。宽屏 1440 × 960 核对首屏操作，窄屏使用浏览器视口模拟。
- 此次仅涉及界面及相关测试，未改后端、授权或数据库，无需 SQL。未重跑全站、真实设备、真实模型、生产部署，前次已复现的两项拆书问题仍单列。必要时只回退本次组件、页面辅助函数和对应浏览器用例至前次管理页实现。交付前核对 Git 改动、未跟踪文件和文档链接并执行 `git diff --check`。

## 智能体删除与刷新修订

SD-24，W1 02、14，W2 07，W4 15，原型 36、37，AM-2。用户反馈新增后删除最后一项出现双重空状态，页内和浏览器刷新不一致，回收站缺少彻底删除。普通目录、归档与回收站分别处理，普通删除后选择其余可用项，空目录可直接新建，回收站入口保留。刷新不带回过期详情。彻底删除仅限本人已回收的整组版本，必须明确确认，按基准和幂等键处理，保护历史关联、稿件和其他资源。先用合成数据验证失败，再复测恢复、跨作者、陈旧状态、引用和刷新。实际数据库影响与验证结果按本次实施后记录。

### 2026-12-24 删除与刷新验证

本次覆盖 SD-24、AM-2，W1 02、14，W2 07，W4 15，Web 原型 36、37。普通目录只按可见角色选择详情，若仅剩归档则展示归档，若仅剩回收项则直接新建。回收站地址使用 agentView=trash。普通删除后可恢复为停用。彻底删除须明确确认全部版本，有引用再确认保留历史。按[接口约定](../../../doc/04-API接口规范.md#32-智能体目录样本与角色套件)，本人确认记录与回执同事务提交后立即不可恢复，由[常驻 Worker](../../../apps/lullomi-server/domains/management/commands/worker.py)调用[维护清理](../../../apps/lullomi-server/domains/maintenance.py)。除角色版本、绑定关系和归档标记外，已有流程、技能、任务、候选、稿件和备份均独立保留。旧绑定需更新后才能运行。复用已有表和审计字段，不涉及数据库结构、迁移、初始化、存量转换或手动数据库执行，无需新增 SQL 脚本。

使用 AM 合成角色、独立 PostgreSQL 16.2 和回环模拟模型。临时证据目录 `/tmp/lullomi-agent.aVVC38` 记作 `$AM`。

- [后端专项](../../../apps/lullomi-server/tests/test_agent_management.py)初次两项因缺少清理入口失败，旧 Web 构建删除后未找到配置表单，见 `remove-red.log`、`remove-web-red.log`。注入单项数据库异常复现批次中断，见 `agt-retry-red`。修复后验证回滚、重试、跨作者隔离、重复与过期操作、候选轨迹、排队授权失效。
- 后端运行 `uv run --locked python -m pytest -q tests/test_agent_management.py tests/test_maintenance.py --tb=short --show-capture=no` 通过 33 项，`uv run --locked python -m pytest -q --tb=short --show-capture=no` 通过 457 项，见 `agt-retest` 和 `agt-full`。`uv run --locked ruff check .`、`uv run --locked ruff format --check .` 及同前缀的 `python manage.py check`、`python manage.py makemigrations --check --dry-run`、`python manage.py migrate --plan` 均通过，无待迁移项。
- `DJANGO_SETTINGS_MODULE=config.test_settings uv run --locked python manage.py export_contract ../../doc/api/openapi-v1.json` 和 Web `npm run api` 更新接口与类型。复导至 `$AM/agt-check.json` 和 `$AM/agt-check.d.ts`，分别用 `cmp` 核对一致，228 条路径、279 个操作、364 个模型。
- [页面专项](../../../apps/lullomi-web/e2e/agentManagement.spec.ts)使用 Node 24 和 Chrome。首次构建发现异常处理函数返回类型推断错误，已修复。最终 `npm test` 通过 37 项，`npm run build -- --outDir "$AM/agt-fix"` 通过，`npm run test:e2e -- --output "$AM/agt-results" e2e/agentManagement.spec.ts e2e/exchange.spec.ts e2e/model.spec.ts:112` 通过 13 项，含两种刷新、确认和取消、跨标签恢复、回执丢失与删除后读取中断。见 `agt-unit`、`agt-build`、`agt-e2e`、`agt-images/agent-trash.png` 和 `agt-images/agent-confirm.png`。交付检查包括 `git diff --check`、`git status --short --untracked-files=all`、新文件行尾和变更文档链接核对。

未跑全站浏览器回归、真实设备、真实模型、批量性能与生产部署。前次拆书两项失败仍单列。维护任务按周期处理，作品失效、作者停用或锁冲突可能延后清理。旧应用不识别彻底删除标记。回退时先停用彻底删除入口、核对并清理已确认的待处理版本，若有未清理项必须保留目录排除与禁止恢复逻辑。同步回退接口、Worker、Web 和契约快照，保留审计和幂等记录，已清理配置无法通过应用回退恢复。上线时应同步更新常驻 Worker。
