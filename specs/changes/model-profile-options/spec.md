# 逐模型配置与能力管理

## 目的与范围

SD-23、24，第 1、4 批，A10、U12，涉及 W1-02、W4-13 的模型选择，不改变编排或授权。以用户截图和只读 PI-Desktop f07721ff 的 ModelAdvancedSettings、model-limit-presets、thinking-levels、native-web-search 为交互依据。在现有模型管理页给首个模型、追加模型和已保存模型共用一份表单。沿用项目松绿、浅砂色和分段按钮。自定义沿用手输模型 ID。复用 0005 已有的 model_profile.params 和 abilities，无结构、迁移、初始化或存量数据修改，无需执行 SQL。

## 契约与验收条件

- 新建和追加接受可选 settings，列表读回明确字段。PATCH /connections/{connection_id}/profiles/{profile_id} 只允许本人在已授权连接下用 lock_version 和幂等键保存设置，禁止改动模型 ID、价格、密钥及授权。旧请求和重复添加不改已有配置。验证跨账号、错父级、无授权、重放、版本冲突和无效参数。
- 别名只用于展示和搜索。上下文窗口与最大输出允许正整数或留空，十进制、二进制预设精确匹配。七档思考多选，默认值随可选项收敛，支持省略、标准与自适应，Chat 的强度参数有自动、发送、不发送三态。协议变化不带入不兼容参数。配置应用于测试和实际适配器，授权和版本复核保持有效。
- 图片、PDF 和子任务自动调度标注能力，不扩大文件、作品和工具权限。按用户补充要求排除生图模型。原生联网限 Responses、Anthropic，Fast 限 Responses，无签名思考回放限 Anthropic。明确费用和使用边界。不新增媒体生成、上传或自动委派工作流。
- 验证旧配置、模拟外发和失败路径、前后端契约、保存刷新、离开保护、宽窄屏布局。使用独立测试库、合成账号和回环服务，不调用真实模型。

## 审核修订范围与验收条件

- 用合成 SSE 验证 Anthropic 托管搜索的参数片段不进入本地工具，未知索引仍拒绝。Responses 按不同本地调用计数，允许搜索与四个本地工具共存，拒绝第五个。
- 任务与模型在登记调用前计入实际回放思考和原生工具声明。普通写章、流程节点及备用、拆书将生效配置绑定到预览，配置变化须重新预览，旧提交不入队。
- 别名沿用展示和搜索语义。编辑仍校验行版本，单改别名保留执行版本、测试状态和历史结果。实质改动继续阻止旧授权外发与旧结果采纳。沿用现有 JSON 字段，无需执行 SQL。
- 模型 PATCH 要求幂等键，账号 PATCH 保持原契约。追加模型丢失回执时，同一请求复用幂等键，成功或已存在均刷新列表和测试目标。
- 用户补充要求策划对话建书直接使用模型管理设置。移除独立输入预算，首轮、续聊、分支、预览、压缩与工具请求统一采用所选模型的窗口扣除显式最大输出。未设窗口沿用原默认 64000 字符，已设窗口不再受旧档位限制。保留手动压缩和检索。验证切换模型、超长拒绝和调用参数。

## 第三轮复审范围与验收条件

沿用本次变更，处理 SD-07、08、11、13、19、23、24、27、31，第 1～4 批的两项并发和兼容问题。沿用已有表、数据与版本，无迁移或 SQL 交付。

- 任务入队在末次授权读取前，按稳定顺序锁住所有实际目标，沿用配置编辑的连接锁，覆盖检查、任务写入、派发与回执提交。先完成的改动须被复核发现。后到的编辑等待事务结束，提交后换版仍由 Worker 阻止旧任务外发。用独立 PostgreSQL 连接在任务插入前验证等待及锁释放，覆盖主模型、备用、候选和流程覆盖。
- 旧 Web 明传 context_chars 的建书请求只可按本人、原路径、原键和原参数重放已存在的旧回执。兼容手写直发先重复预览再以原键提交的顺序。新请求和不匹配的重试不得使用旧预算入队。保持省略字段的兼容、公开契约及新页面不提供独立预算。复测未知键、异参、越权、旧任务删除及调用数。

## 第三轮复审验证记录

2026-12-25，基线 686ebd4，第 1～4 批，W1～W4，A10、U02、U12、U17、G04。以下为当前验收结果，取代前两轮关于显式旧预算一律返回 422 的限制。使用隔离 PostgreSQL 16.2、合成作者、local 和回环模型。下列日志名对应本机临时目录，日志未纳入版本控制。

- **复现与锁等待**　先在[模型配置测试](../../../apps/lullomi-server/tests/test_model_options.py)的任务插入前启动另一个会话提交 PATCH。原实现中问答、候选、备用和流程覆盖四项均提前完成编辑。见 third-red-lock。[任务入口](../../../apps/lullomi-server/worker/engine.py)现在持有作者锁，按 ID [先锁连接再锁模型](../../../apps/lullomi-server/domains/connections.py)，随后计算授权摘要，持锁至任务、派发事件与回执提交。通过 pg_locks 和 pg_blocking_pids 核实后到的编辑在等待，编辑完成后可见已入队任务。首次复测误以为领取过期任务时 tick 返回真，核对实际逻辑后改验返回假、状态 stale、零外发。反向测试先编辑后入队，等待后重新读取并返回 409 stale_question，无任务、范围或派发。见 third-lock、third-reverse 和 third-scope-final。
- **旧页面恢复**　[对话测试](../../../apps/lullomi-server/tests/test_discussions.py)先复现显式提交和重新预览两项失败，见 third-red-legacy。[建书对话](../../../apps/lullomi-server/domains/discussions.py)只用旧字段查验已有回执。旧页面直发先以独立请求键预览，仅返回能核实原提交指纹、任务 ID 和归属的历史快照。提交按原路径、原键、原参数与 If-Match 取回原任务。同键异参 409，未使用的键配旧预算 422 且不占键。已删除对话与其他作者不可读。实现选择兼容原范围内完全相同的非默认旧预算，只有默认 64000 可以省略后重放。新任务仍由模型管理决定上下文。
- **后端**　在 apps/lullomi-server 取消 Web 专用变量，使用 uv run --locked 执行 python -m pytest -q tests/test_model_options.py tests/test_discussions.py tests/test_contract.py tests/test_review_followup.py，138 项通过。python -m pytest -q 全量 582 项通过。ruff check .、ruff format --check .、python manage.py check、python manage.py makemigrations --check --dry-run 通过，无迁移差异。python manage.py export_contract 导出后 cmp 一致，236 条路径、289 个操作。[公开契约检查](../../../apps/lullomi-server/tests/test_contract.py)确保不暴露旧预算。独立空库和文件卷执行 python manage.py migrate --noinput、python tests/process_smoke.py，双会话冲突、四条写作路径、Worker 重启、SSE 续接、工具往返与文件隔离通过。见 third-scope-final、third-full、third-api.json、third-migrate、third-process。
- **Web 与升级**　在 apps/lullomi-web 执行 npm run api 并 cmp、npm test、npm run build，生成类型一致，40 项单测、类型检查和构建通过。npm run test:e2e -- e2e/model-settings.spec.ts e2e/model.spec.ts e2e/planning.spec.ts 在 Chrome 通过 69 项。另用 git archive HEAD 导出基线前后端到临时副本，构建旧 Web 并迁移独立空库。临时副本运行 npm run test:e2e -- e2e/compat.spec.ts 通过 1 项。旧 API 收到显式 64000，拦截并丢弃 202 响应，切换至当前 API 和 Worker。原标签页重试后两次提交键和任务 ID 一致，回环服务只有一次连接测试和一次策划请求。见 third-api.d.ts、third-unit-web、third-build-web、third-e2e、third-build-old、third-migrate-old、third-upgrade-final。跨版本脚本仅用于本机验证，仓库保留后端回归用例。
- **升级与回退**　同步更新 API、Worker 与 Web。旧页可核对已提交请求，新提问须刷新。并发编辑同一连接可能短暂等待入队提交，持锁期间不调用模型。回退前暂停派发、核对在途请求，再配套恢复代码、契约与 Web，重新预览。沿用 0005，无表结构、初始化、存量转换或迁移变更，无需执行 SQL。未测整站浏览器套件、真机、生产锁等待、真实供应商、部署及线上回退。后续真实端点验收需另获授权。本轮启动的 API、Worker 和隔离 PostgreSQL 已停止。
- **交付检查**　git diff --check HEAD、git diff --cached --check、新增文件空白、文档相对链接和账号资料契约对照通过。git status --short --branch --untracked-files=all 显示 44 个已跟踪文件修改、7 个未跟踪文件、0 暂存，未提交或发布。

## 第二轮复审范围与验收条件

沿用本变更，覆盖 SD-07、08、11、13、19、23、24、31，第 1～4 批，G04 全书问答及审稿、提取、策划、工具往返和追加模型。沿用已有字段与表，无需执行 SQL。

- 问答选择模型时，预览和提交绑定同一授权与模型执行版本。配置变更拒绝旧确认，不能生成任务或范围记录。保留无模型检索、仅改别名和已成功请求重放。
- 批量审稿、旧稿分析、作品内策划等在预览校验到入队之间模拟换版，拒绝拿新配置执行旧确认。提取记录应与所用模型一致。
- Anthropic JSON 和 SSE 按顺序回放带签名的空思考块及脱敏块，纳入预算，保持数量、长度、模型和工具回合隔离。
- 建书对话兼容旧默认 64000 的幂等指纹与新指纹，异参仍冲突。显式旧预算的回执恢复见第三轮。追加模型直至列表刷新完成保护表单，失败保留原值，之后可继续添加。

## 第二轮复审验证记录

2026-12-25，基线 686ebd4，W1～W4 的模型选择、提取、批量审稿、问答、策划和工具回放。下列结果以本轮工作区为准。与第一轮相同的隔离环境，使用合成账号和 demo、local、synth-1～3，未调用真实供应商。临时日志仅供本机核对。

- **复现**　先在后端用 uv run --locked python -m pytest -q 选择[模型设置测试](../../../apps/lullomi-server/tests/test_model_options.py)和[对话测试](../../../apps/lullomi-server/tests/test_discussions.py)的新增场景。问答与交错换版、旧回执共 9 项失败，特殊思考块 11 项失败。本地检索和非法签名增量拒绝已通过。旧 Web 产物在刷新延迟时仍允许编辑，Chrome 断言失败。证据为 second-red、second-red-thinking、second-red-e2e。
- **确认与入队**　[问答和提取](../../../apps/lullomi-server/domains/memory.py)、[批量审稿](../../../apps/lullomi-server/domains/review.py)、[作品策划](../../../apps/lullomi-server/domains/planning.py)使用同一次模型读取生成配置和预期授权，[入队](../../../apps/lullomi-server/worker/engine.py)时复核。用两个独立数据库连接在提交入口交错执行 PATCH，七条路径均保留外部修改，没有派发、任务、问答范围或分析项。定稿仍成功。另验同键重放、仅改别名、撤销再授权、跨账号与本地查询。见 second-interleave、second-ownership。
- **回放**　[适配器](../../../apps/lullomi-server/adapters/provider.py)对 JSON 和 SSE 的签名空块、脱敏块按序回放并计入预算，继续限制类型、数量、大小、模型和执行版本。[建书对话](../../../apps/lullomi-server/domains/discussions.py)通过[幂等匹配](../../../apps/lullomi-server/common/db.py)兼容旧版默认 64000 指纹，不恢复独立上下文设置。校验不同问题、分支、If-Match 和非默认旧预算仍冲突。
- **后端验证**　在 apps/lullomi-server 取消 Web 专用环境变量，uv run --locked 执行 python -m pytest -q，专项 218 项通过，增加独立连接和授权检查后全量 573 项通过。ruff check .、ruff format --check .、python manage.py check、python manage.py makemigrations --check --dry-run 通过，未发现迁移。python manage.py export_contract 导出后 cmp 一致，236 条路径、289 个操作、385 个模型定义。单独 smoke_ 空库和文件卷执行 python manage.py migrate --noinput、python tests/process_smoke.py，四条写作路径、双会话冲突、Worker 重启、SSE 续接、工具往返和文件隔离通过。见 second-scope、second-final-full、second-api.json、second-migrate、second-process。
- **Web 验证**　在 apps/lullomi-web 执行 npm run api 并 cmp、npm test、npm run build，契约一致，40 项单测、类型检查和构建通过。独立 API、Worker 和同源生产构建执行 npm run test:e2e -- e2e/model-settings.spec.ts e2e/model.spec.ts e2e/planning.spec.ts，Chrome 69 项通过。[追加测试](../../../apps/lullomi-web/e2e/model-settings.spec.ts)等待列表刷新，验证[表单](../../../apps/lullomi-web/src/features/ai/ConnectionDetail.vue)锁定及再次添加。[问答测试](../../../apps/lullomi-web/e2e/model.spec.ts)跨页修改模型，确认旧请求没有调用，问题保留，[新预览](../../../apps/lullomi-web/src/features/story/Questions.vue)和回环请求均为最大输出 8192。见 test-second、build-second、second-api.d.ts、second-e2e。
- **升级与回退**　API 新增可空 QuestionPlan.target，先同步部署 API 与 Worker，再刷新 Web。升级前未确认的模型问答、批量审稿、旧稿分析预览须重做。兼容原有不带预览标识的直接请求。此轮曾拒绝所有显式旧预算，第三轮已兼容回执恢复。回退须暂停派发和旧页提交，核对在途调用，配套恢复代码、契约和 Web 后重新预览。无需执行 SQL，无迁移或存量数据改动。全站浏览器套件、真机、真实供应商分词及计费、部署及线上回退未测。后续真实调用须另获授权。
- 已停止本次启动的 API、Worker 和隔离 PostgreSQL。核对 git diff --check、新增文件空白和相对链接、账号资料契约及数据库文件范围。44 个已跟踪文件修改、7 个未跟踪文件、0 暂存。未提交或发布。

## 复审与策划对话联调

2026-12-25，基线 686ebd4，仍在同一工作区完成。新增覆盖 SD-19、20、23、24、27，U02、U12、U17，第 1、4 批，工作流 W1-02、W4-13 与单章审稿。后续结论优先于下文初次验证。

- 用户确认建书对话沿用模型管理、排除生图。实现采用字符估算，已设置窗口时预留显式最大输出，未设置时对话输入沿用 64000 字符。旧任务仍取该轮快照。别名只影响编辑行版本，服务端在已有 params 内保留改名前的执行版本，后续非别名编辑清除该标记。客户端不能指定此值。其余能力变化仍需重新预览。见[配置转换](../../../apps/lullomi-server/common/model_settings.py)、[对话入口](../../../apps/lullomi-server/domains/discussions.py)、[上下文整理](../../../apps/lullomi-server/worker/planning_agent.py)及[对话面板](../../../apps/lullomi-web/src/features/books/NewDiscussion.vue)。
- 先用 python -m pytest -q tests/test_{model_options,provider,contract,discussions}.py 得到 15 个失败，再单测对话继承与压缩得到 3 个失败。修复[流式工具和预算](../../../apps/lullomi-server/adapters/provider.py)、[提交复核](../../../apps/lullomi-server/worker/engine.py)、[普通写章](../../../apps/lullomi-server/domains/tasks.py)、[拆书](../../../apps/lullomi-server/domains/studies.py)和[接口头](../../../apps/lullomi-server/common/contract.py)。单章审稿曾允许替换预览中的检查项，补用例后统一预览与提交准备步骤。用例见[模型配置](../../../apps/lullomi-server/tests/test_model_options.py)、[协议](../../../apps/lullomi-server/tests/test_provider.py)、[建书](../../../apps/lullomi-server/tests/test_discussions.py)与[契约](../../../apps/lullomi-server/tests/test_contract.py)。
- 后端目录隔离 Web 环境变量，使用 uv run --locked 执行 python -m pytest -q，最终 556 项通过。ruff check .、ruff format --check .、python manage.py check、python manage.py makemigrations --check --dry-run 均通过，116 个 Python 文件，迁移无差异。python manage.py export_contract 与 npm run api 重生成后各自 cmp 一致。OpenAPI 236 条路径、289 个操作、385 个模型定义。与基线比对 PATCH /me 无变化。另建独立 smoke_ 空库和临时文件卷，执行 python manage.py migrate --noinput、python tests/process_smoke.py，四条写作路径、并发冲突、Worker 重启与 SSE 续读、工具往返和两作者隔离通过。临时目录下的 review-red、discussion-red、review-scope、review-final-full、review-final-process 供本地核查。
- 兼容和回退。模型创建与追加保留原字段。建书对话去掉独立 context_chars，旧页面如需发起新任务须先刷新，旧回执重试见第三轮记录。升级前未确认的写作和拆书预览须重做。先停止派发，再同步更新 API、Worker 与 Web。回退时暂停在途任务，配套恢复代码、接口快照和 Web 产物，核对未决调用后重新预览。无表结构、初始数据、批量转换或迁移变化，无需执行 SQL。真实供应商、Token 计费、真机、部署与线上回退未验证，后续须获授权再验证。

- Web 目录执行 npm run api、npm test、npm run build，40 项测试和类型检查、构建通过。先用 Chrome 拦截 POST 成功回执，复现重试键变化及另一标签先追加后测试列表不刷新。修正[连接详情](../../../apps/lullomi-web/src/features/ai/ConnectionDetail.vue)并补[两条追加用例](../../../apps/lullomi-web/e2e/model-settings.spec.ts)。另复现预览只提示地址变化，增加原地刷新并验证不会发送。重启隔离 API 和 Worker 后用同源生产构建执行 npm run test:e2e -- e2e/model-settings.spec.ts e2e/model.spec.ts e2e/planning.spec.ts，最终 67 项通过。见[策划回环参数与跨标签用例](../../../apps/lullomi-web/e2e/model.spec.ts)。1M 和 8Ki 对应 991808 字符可用输入，模拟服务收到 8192 和 medium。覆盖 1440、390、320 px，临时日志 review-final-e2e 与 shots/planning-model.png 仅供本机核对。未运行全站浏览器套件。git diff --check、新增文件空白和相对链接检查通过，42 个已跟踪文件修改、7 个未跟踪文件、0 暂存。未提交或发布。

## 验证记录

2026-12-25，工作区基线 686ebd4。macOS ARM64，Python 3.13.7、隔离 PostgreSQL 16.2（私有 Unix socket）、Node 24.22.3 和 Chrome。合成模型 synth-1、synth-2、local，使用临时文件卷、回环服务与 httpx.MockTransport。未使用真实密钥、作者资料或外部模型。

- **后端**　在 apps/lullomi-server 用 uv run --locked 执行 ruff check .、ruff format --check .、python manage.py check、python manage.py makemigrations --check --dry-run，116 个 Python 文件检查通过，迁移无差异。python manage.py export_contract 导出 236 条路径、289 个操作，临时快照经 cmp 一致。实现见 [connections.py](../../../apps/lullomi-server/domains/connections.py)、[配置校验](../../../apps/lullomi-server/common/model_settings.py)、[请求映射](../../../apps/lullomi-server/adapters/model_options.py)及 [Worker](../../../apps/lullomi-server/worker/engine.py)。
- **复测**　先用 [test_model_options.py](../../../apps/lullomi-server/tests/test_model_options.py) 复现设置提交 422、旧模型未投影、限额及思考未进请求等缺口。首次完整回归有 8 项失败。恢复按归属查单个配置的原读取入口，保留按 profile_id 指定能力。隔离 Web 的限流和静态目录变量后 524 项通过。另用交错编辑复现校验后读到新参数，改成先固定本次配置再核验授权版本。更新相应测试替身，复测配置变更、版本冲突、容量不足零调用、协议切换、原生工具共存、思考块隔离和默认请求。python -m pytest -q 完整回归 532 项通过。
- **独立进程**　在单独 smoke_ 空库执行 python manage.py migrate --noinput 和 python tests/process_smoke.py。两作者四条写作路径、两个会话冲突、两次 Worker 重启和两次 SSE 续接、单章工具往返与文件隔离通过。未改生产数据库或安装新依赖。
- **Web**　在 apps/lullomi-web 执行 npm run api，复生成后 cmp 一致。npm test 通过 40 项，npm run build 含类型检查通过。启动隔离 API、Worker 和同源生产构建，运行 npm run test:e2e -- e2e/model-settings.spec.ts e2e/model.spec.ts e2e/planning.spec.ts，62 项通过。追加模型提示曾早于列表刷新，已调整到刷新后。最后增加丢失回执与双标签冲突用例，重启服务后对前两个文件用 -g '模型配置 ·|更新服务地址|自动调用继承|主笔，拒绝|画布绑定技能|策划 Agent 首轮' 复测 10 项通过。两轮有重叠，未跑完整站点浏览器套件。见[配置用例](../../../apps/lullomi-web/e2e/model-settings.spec.ts)、[回环测试](../../../apps/lullomi-web/e2e/model.spec.ts)和 [ModelOptions](../../../apps/lullomi-web/src/features/ai/ModelOptions.vue)。1440、390、320 px 无横向溢出，隔离目录 shots/desktop.png、shots/mobile.png 仅作本机查看。
- **交付边界**　截图确定所需选项，协议映射和输入按字符估算是本次实现选择。供应商实际分词、计费、联网结果、加速效果、真机与部署未验证，需授权后按端点另验。先更新 API、Worker 和 Web 再编辑，模型创建与追加可继续提交旧格式。建书对话的升级要求见上文复审记录。回退时停用在途任务并恢复本次代码和契约，旧程序忽略新配置，重新升级后需复核选项。未变更数据库结构或初始化数据，无需执行 SQL。已核对新增文件、未跟踪文件与 git diff --check，不提交或发布。
