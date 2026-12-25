# 策划对话列表与点选回答

## 目的与范围

SD-01、19、23，第 1、2 批，U01、U02、A10，原型 10。建书前的个人策划对话在进行中也应可切换，点选回答即确认该轮外发。新书和已有作品均支持直接发送和可选预览。保留已有作品的三方案、个人对话的停止、分支、压缩、工具权限、最终核对建书与 W1～W5 编排。复用 0005 已有任务 JSON，不修改表结构、初始化数据和迁移，无需执行 SQL。

只读参照 PI-Desktop f07721ff4 的 SidebarSessionRow.tsx（当前行、状态、时间与切换）和 openclaw 32f5a4c252b 的 chat-question-answer-controls.tsx（选项、选择与自行作答）。面向同时构思多本书的作者，延续现有松绿与砂色的自然风格和衬线标题。桌面侧栏标记当前会话，窄屏展开列表。最新提问下的选项整行可点，历史选择有回显。

## 契约与验收条件

- GET /me/book-discussions 按作者返回末轮，保留 question 摘要，新增稳定标题和时间。新分支独立列出，已建书不列。列表可搜索、另开、恢复当前项，切换中断旧订阅而不停止任务，不混入别段问答、输入或草案。
- GET 详情中完成轮可带 follow_up（一个问题和 2～6 个互异短选项），兼容旧 directions。拒绝无效结构，不执行模型提供的操作。点一次即可继续，明示目标与范围，先校验预览，再带 context_hash、授权版本和幂等键提交。仅发送点选文字和本段授权上下文，不附带其他选项、未发送的输入或队列。只允许当前轮作答，仍可自由输入。
- 禁外发、目标变化、预览失败、重复点击、回执丢失要可恢复且不自动重发。复测桌面与窄屏、分支、停止、刷新、确认建书。隔离 PostgreSQL、模拟模型、后端测试、接口快照、前端类型、构建和浏览器回归。

## 追加的阅读体验验收

作者反馈长回复需要在页面和小消息框反复滚动。重排新书对话页为视口内的会话列表、宽消息区与底部输入区。模型与草案改为按需查看，提供专注阅读、定位最新和返回选项。长回答和流式更新时，输入区保持可见，向上阅读时保留当前位置，桌面及窄屏验证消息区实际高度与页面无额外滚动。

## 追加的直接发送验收

手写消息也以「发送」为主操作。点击或 Ctrl / ⌘ + Enter 即确认本轮，自动取得只读范围校验值并提交，不必再点确认。保留可选的「预览」查看上下文、编辑纪要和处理模型设置，重定向运行中任务的改问仍明确提示停止原请求。本轮操作不授予建书权限。无模型、空白输入、组合输入、网络失败和模型变更不能误发，失败保留原文，同键恢复。

已有作品的策划对话也要支持直接发送和快捷键。未允许外发时先在输入区明示勾选，勾选本身不发请求。预览仍可查看和关闭，关闭不外发。沿用原作品接口的地址版本、模型版本和可选的一份参考版本，保留三套待选方向、单独锁定及采纳。

旧作品返回三套方向后，手机与桌面都应在同一视口内读方案和发送追问。沿用新书对话的页面高度，窄屏可切换模型与草案并返回，保留作品概览和保存退出入口。

## 验证记录

2026-12-25，第 1、2 批，SD-01、19、23，U01、U02、A10。作者要求缩短从输入到发出的操作，兼顾多段对话和长回复。采用可选预览、底部输入和可收起的会话列表。手写、点选和发送组合都不再要求额外确认。停止旧请求后改问及创建作品仍需单独确认。

采用合成输入 SESSION-TITLE、CHOICE-LETTER、DIRECT-SEND、LONG-READ、BOOK-REFERENCE。使用私有套接字上的隔离 PostgreSQL 16、Django ASGI、独立 Worker、Node 24、Chrome 和回环模拟模型。测试结果只覆盖这些环境。

1. [服务与测试](../../../apps/lullomi-server/tests/test_discussions.py)新增会话标题、分页、分支、作者隔离、追问题干、未选项和五种无效选项验证。修改前首轮结构化追问无法读取。修改[个人会话](../../../apps/lullomi-server/domains/discussions.py)及[上下文](../../../apps/lullomi-server/worker/planning_agent.py)后，专项 26 项通过。后端执行 `python -m pytest -q --tb=short --show-capture=no`，490 项通过。执行 `ruff check .`、`ruff format --check .`、`python manage.py check`、`python manage.py makemigrations --check --dry-run` 均通过。用 `python manage.py export_contract` 导出后与 [OpenAPI](../../../doc/api/openapi-v1.json) 比对一致，235 条路径、287 个操作。用 openapi-typescript 生成的类型与 [api.d.ts](../../../apps/lullomi-web/src/shared/api.d.ts) 一致。
2. [新书](../../../apps/lullomi-web/src/features/books/NewDiscussion.vue)、[列表](../../../apps/lullomi-web/src/features/books/DiscussionSessions.vue)、[选项](../../../apps/lullomi-web/src/features/books/DiscussionChoices.vue)和[已有作品](../../../apps/lullomi-web/src/features/books/Discussion.vue)使用[同一页面框架](../../../apps/lullomi-web/src/features/books/CreateBook.vue)。Web 执行 `npm test`，40 项通过。`npm run build -- --outDir <隔离目录> --emptyOutDir` 通过 vue-tsc 和生产构建。执行 `npm run test:e2e -- e2e/model.spec.ts e2e/planning.spec.ts`，最终 54 项全部通过。见[用例 38](../../../doc/18-Web原型与验收对照.md#e38)、[105～118](../../../doc/18-Web原型与验收对照.md#e105)、[模型](../../../apps/lullomi-web/e2e/model.spec.ts)及[策划](../../../apps/lullomi-web/e2e/planning.spec.ts)断言。
3. 初测发现窄屏导航挤占阅读区、切到空白对话残留旧片段、自由作答缺少题干及未配置模型时入口不明显，已修复并复测。直发后丢失回执的用例曾提前拦截首轮，改为等选项可用再拦截续问，专项 `--repeat-each=3` 连续通过。已验证撤权、组合输入、普通回车换行、快捷键、重复点击、校验失败保留原文及手动重试复用原键。已有作品最初仍要求预览，返回三方案后顶部导航与输入框不能同屏，新增断言先失败。调整布局后桌面与手机均可读方案和直接发送，授权只写一次，未引用内容不外发。
4. 用 LULLOMI_CAPTURE 在仓库外保留合成截图。1440×960 新书消息区 631 px，专注模式 780 px，已有作品方案区 571 px。390×844 两处分别为 536 px 和 467 px。320×640 检查输入和发送入口及横向溢出。对应截图 sessions-sidebar、sessions-focused、sessions-choices-mobile、sessions-compact、new-discussion、new-discussion-mobile、new-discussion-compact。已核对工作区新增及已有文件，运行 `git diff --check` 和 `git diff --cached --check`。隔离 API、Worker 与数据库已关闭。

## 兼容性与回退

- 本次无数据库变更。会话标题和追问写入 0005 已有任务 JSON，旧任务可回读首问并继续使用原方向。无需 migration、全量或增量 SQL、README 数据库变更记录及数据库回退。保留工作区前次升级的文件。
- [接口契约](../../../doc/04-API接口规范.md#新书连续策划与确认建书)、[页面](../../../doc/06-页面与交互.md)、[后端记录](../../../doc/15-后端实现与验证记录.md)及[Web 记录](../../../doc/17-Web实现与验证记录.md)同步。发布或回退时先等运行中任务结束或由作者停止，同步切换 Web、API、Worker。回退到上版 Agent 后新选项不会显示，可继续手写。未发送文字仅留在当前页面，离开或刷新后不会恢复。
- 未调用真实模型，未在移动真机、实际站点及无关整站流程上验收。未发布或重启实际站点。后续在同版服务部署后可由作者使用已授权连接核对真实流式表现及追问质量。
