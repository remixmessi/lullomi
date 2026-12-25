# 新书策划 Agent 会话

## 目的与范围

第 1、2 批，SD-01、19、23，U01、U02、A10，原型 10。修复发送后长时间没有可见反馈、无法停止和继续的问题。沿用个人策划任务、模型适配器、私有事件和已有工具校验。已有作品的方案选择、W1～W5 编排、正文授权与建书确认边界保持不变。复用 0005 的任务 JSON、调用和事件，无表结构、初始化数据或迁移变更，无需执行 SQL。

只读对照 PI-Desktop 的 packages/agent-runtime/src/runtime.ts、stream-coalescer.ts、pi-runtime-compaction-plan.ts 和 openclaw 的 src/agents/embedded-agent-runner/runs.ts、sessions/compaction/checkpoint.ts、src/gateway/server-methods/chat-aborted-partial.ts、src/sessions/session-controller.steer.ts。映射为可中断的单轮执行、增量合并和有序回放、部分答复、工具循环、状态及用量、近期完整轮次与可追溯摘要、补充方向、待发追问、历史分支和恢复。工具仅检索本次授权的草案和本段对话。每次新增外发内容都经作者预览确认。禁止自动重发结果不明的调用，不增加系统执行权限。

## 验收条件

- 不填书名也能讨论。模型尚未结束时能看到自然语言，事件不泄露结构化草案、工具参数和推理。高频小片段合并，跨断线、刷新和标签页按序恢复，不重发问题。停止覆盖排队、首字前、输出中、工具间隙，取消后保留问题和可见片段，迟到结果不写回。
- 手动及按预算压缩旧轮次，保留近期问答、锁定字段和作者决策，预览显示实际发送范围。按需查询仅限本轮核准的历史和草案。越权、工具重复、超限、撤权、错误格式和外部结果不明各自安全收敛，展示可行的恢复操作。
- 允许停止后继续、改问、暂存追问和从历史另开分支。仅作者最终确认才创建作品，不带入未选备选、失败输出和其他作品。隔离 PostgreSQL、回环模型、真实 ASGI 和 Worker、浏览器验证，更新接口快照和交付记录。

## 实现选择与兼容性

- 用户确认的范围为建书前连续对话、流式输出、停止、上下文压缩与参考项目适用于创作的 Agent 能力。原问题的直接可见原因是 Web 只读取终态，旧 Worker 还会对每个原始分片锁表行、查授权、续租和写事件。无法从已有证据归因到具体模型或网络环节。没有重发真实请求。
- [个人会话服务](../../../apps/lullomi-server/domains/discussions.py)、[上下文及检索](../../../apps/lullomi-server/worker/planning_agent.py)、[模型读取](../../../apps/lullomi-server/adapters/live.py)、[正文投影](../../../apps/lullomi-server/worker/discussion_stream.py)、[对话页](../../../apps/lullomi-web/src/features/books/NewDiscussion.vue)和[事件消费](../../../apps/lullomi-web/src/shared/events.ts)使用同一任务的状态、代次和事件序号。新建任务带流版本，旧任务只读完整回复。模型按既有 JSON 协议优先给出回复并附可选纪要。不支持流的端点收到完整响应后才显示正文。工具默认关闭，启用后限本人本段问答及本轮草案。补充指令在确认后以停止原任务和提交新问题实现，旧请求可能已有费用。暂存最多五条追问，均待核对后才发送。
- 本地压缩用整轮纪要与摘录，避免为压缩额外外发。按字符预算，不能精确预测各模型的 Token 消耗。极长的旧纪要可能省略细节，锁定项随草案完整发送，可在发送前编辑纪要或批准检索旧问答。没有接入系统命令、浏览器控制、通用脚本、跨作品检索和无人确认的自动重发。外部响应不明须先核对，停止仅保证本站不再采纳迟到输出。
- [API](../../../doc/04-API接口规范.md#新书连续策划与确认建书)、[工作流](../../../doc/05-AI核心与工作流.md)、[交互](../../../doc/06-页面与交互.md)、[权限](../../../doc/08-安全与权限设计.md)、[验收](../../../doc/11-测试与验收.md)、[接口交接](../../../doc/16-后端接口交接.md)、OpenAPI 与生成类型已同步。无新 SQL。升级与回退均应在已入队任务结束或作者停止后同步切换 Web、API、Worker，保留 0005 数据库。旧代码无法识别新任务的压缩与工具范围，禁止用旧 Worker 消费新版待执行任务。

## 验证记录

2026-12-25，合成输入 AGENT-STREAM、AGENT-STOP、AGENT-MEMO、AGENT-TOOLS、AGENT-QUEUE。独立 PostgreSQL 16.2 私有套接字、Django ASGI、独立 Worker、Node 24 与 Chrome。仅回环模型提供模拟协议数据，不使用作者私稿、站点数据库或真实模型。

1. [领域测试](../../../apps/lullomi-server/tests/test_discussions.py)先跑停止续聊、流式片段与长对话工具三组，修改前 3 项失败。实现后验证排队与流中停止、停止后迟到片段、连接无正文超时、工具间停止、代次与作者隔离、SSE 断点、重复工具、待发并发和改问回滚。九轮合成回复每轮 16000 字符，原始请求超过 120000 字符，预算 32000 仍保留最后一轮、纪要、锁定草案和九轮可浏览原文。验证旧任务兼容和调用计量。首次全量发现普通任务计量测试依赖较小的任务快照，收窄新的流处理入口后复测通过。
2. 在 apps/lullomi-server 下执行 `python -m pytest -q --tb=short --show-capture=no`，484 项通过。`ruff check .`、`ruff format --check .`、`python manage.py check`、`python manage.py makemigrations --check --dry-run` 通过。导出 `python manage.py export_contract` 的临时文件与仓库快照一致，235 条路径、287 个操作，生成的 TypeScript 类型也一致。无数据库变化，不执行升级或回退演练。
3. 在 apps/lullomi-web 下执行 `npm test`，40 项通过。`npm run build -- --outDir <临时目录>` 通过类型和生产构建。`npm run test:e2e -- e2e/model.spec.ts e2e/planning.spec.ts` 在隔离站点通过 47 项。[回环服务](../../../apps/lullomi-web/e2e/model.spec.ts)分别悬置首个响应头和分片后续，在两处确认停止后对端收到连接关闭。覆盖刷新续读、上下文编辑、工具配对、取消后回看、重做和会话内查找、无书名多轮确认、并发确认与旧流程。窄屏纪要测试改用已讨论轮数等待第二轮完成，避免误读第一轮的建书按钮。[事件测试](../../../apps/lullomi-web/tests/discussionEvents.test.ts)验证分包、重复事件和断线从新快照继续。
4. 已核对本次新增、修改及工作区原有文件，保留已有 SQL、迁移与文档改动。`git diff --check` 和 `git diff --cached --check` 通过。没有提交、推送、创建 PR。未使用真实模型、未验证供应商停止计费或实机浏览器，未测与策划和模型无关的整站用例。后续部署采用同版前后端、Worker，再由作者选择是否对真实连接发起新问题。

最终调整停止按钮的点击范围与查找渲染，重新运行 Web 构建、40 项单测和 6 项策划专项（与 47 项重叠）通过。使用合成数据核对 1440×960 流式回复和 390×844 纪要编辑视口，无横向溢出。已停止本次隔离 API、Worker 和隔离 PostgreSQL。真实站点重启需单独授权。
