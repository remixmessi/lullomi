# API 接口规范

[设计目录](./README.md) · REST 与 SSE 契约及实现说明 · [数据库详细设计](./03-数据库详细设计.md) · [后端交付要求](./14-后端交付与验收清单.md)

当前服务端以[OpenAPI 快照](./api/openapi-v1.json)和[接口交接](./16-后端接口交接.md)为准。236 条路径、289 个操作均有成功响应定义，JSON 响应声明顶层字段或分支类型。可扩展的流程定义、任务上下文、提案和用户自定义属性仍有动态字段。第 7 节规定每批后端如何核验契约，实测范围见[验证记录](./15-后端实现与验证记录.md)。

## Web 联调契约

缩写按下文定义。以下补充与 [Web 回归](./17-Web实现与验证记录.md)同步，未变更数据库结构。

| 范围 | 约定 |
| --- | --- |
| 验证与找回 | GET /auth/options 的 registration_mode、verify_email、mail_reset 独立生效。注册按响应 verify_email 决定是否验证。POST /auth/recovery 传 email，purpose 选 verify_email 或 reset_password，仅对符合条件的邮箱发送对应类型。旧请求省略用途时按验证状态选择。返回统一的 ok，不代表已经投递。邮件码有效期为 30 分钟，同类重发会替换前一枚 |
| 密码重置 | POST /auth/verify 传 token。POST /auth/reset 传 token 和 password，邮件方式指定 method=email，恢复码方式指定 method=code 和 username。错误方式、用户名不符、已用或过期的码返回 422，事务回滚。旧客户端可省略 method 和 username。重置成功后撤销设备会话和未使用的账号恢复凭据 |
| 账号和资料 | 登录可用用户名或邮箱，共享设备使用浏览器会话。GET B/worlds 读取世界，GET /resources 可传 project_id 限定有效授权。作品和个人导出使用独立请求类型 |
| 建书与封面 | POST /projects 可带 language（默认 zh-Hans，也可选 zh-Hant、en、ja、ko）和 cover_base64。后者为纯 Base64，不含 data URL 前缀。支持静态 JPG、PNG、WebP，最多 1200 万像素，文件上限取 5 MiB 和站点单文件限制中的较小值，同时受账号容量限制。服务端重新编码为最长边不超过 1440 像素的 JPEG。无效图片返回 422，解码或转码后超限返回 413。同键同参重放不重复创建作品和附件 |
| 作品资料 | GET P 返回设置及 lock_version。PATCH P 只传变更项，可带双引号包裹的 If-Match 锁版本，过期返回 412 version_conflict。title 为非空书名，genre、synopsis、cover_base64 可传 null 清除。status 取 active、paused、completed。language 沿用建书范围，仅标记作品。word_target 取 1～9007199254740991 的整数，沿用总字数目标，null 清除 |
| 模型和隐私 | PATCH P 的 writer_model_id、review_model_id 分别预选手动主笔与单章审稿模型。仅接受本人已授权模型 UUID，传 null 解除绑定。临时改选不改默认值，工作流和自动辅助独立配置。PATCH /me/preferences 的 external_allowed 关闭时阻止外发，保留作品自身的 external_allowed。重新开启前核对已有授权 |
| 文件与副本 | 书架和单书返回 cover_id。GET /files/{file_id} 只向本人返回有效作品当前绑定的封面，响应 image/jpeg、inline、no-store。跨账号、换图、移除或删除后原地址不可用。作品包和含作品的个人包携带封面、语言及连载状态，恢复后使用新文件 ID，不继承手动模型绑定、密钥或外发授权 |
| 个人设置 | PATCH /me 传 display_name、avatar（initial、forest、harbor 或 sunset）及 lock_version，过期返回 409 version_conflict。POST /me/password 传 current_password 和 password，成功后撤销所有会话、旧恢复码和未使用的重置凭据，须重新登录。POST /me/recovery-code/rotate 单独换发恢复码 |
| 故事设定 | PATCH B/{集合}/{resource_id} 的集合可为 entities、outlines、plotlines、foreshadows。Web 提交读取时的 lock_version，旧版冲突返回 409。GET B/plotlines/{plotline_id}/outlines 每条含 link_id，DELETE 同一路径加 /{link_id} 仅解除指定关联。重连后的关联有新 ID，旧 ID 不再有效 |
| 资料整理 | POST B/resources/{resource_id}/analyze 可传预览时的 checksum，若资料已修改则返回 409 stale_preview，不启动分析 |
| 分享与审核 | POST /skills/preview 上传 file，返回 definition、excluded 供作者选择，不执行文件。POST /skills/{version_id}/submit 或 /workflows/{version_id}/submit 提交净化包。作者 GET /me/submissions 回看。管理员 GET /admin/submissions 按 status 查看，POST /admin/submissions/{submission_id}/decisions 提交 approved、note。通过后才进入 /public/skills 或 /public/workflows，安装到本人空间仍须核对绑定 |
| 全书检索 | 只读 POST B/search/results 把 1～200 个可打印字符的 q 放在请求体，需 CSRF，不创建任务。category 取 text、entity、world 或 asset。每次返回四类 counts、当前页 items 和 next_cursor。cursor 从 0 起，limit 默认 20、最多 50。exact=true 区分大小写。人物含别名和属性，设定含描述和规则，素材仅含本书当前获授权的正文 |
| 正文定位 | volume_id 和 chapter_id 限定正文，include_drafts 默认 true。仅检索当前草稿与定稿，同版去重，按目录顺序每段返回首处命中。id 为章 ID，附 revision_id、paragraph_id、is_final、is_draft、从 1 起的 paragraph 和段内 Unicode 码点区间 [start, end)。before、match、after 只含短摘录。修订不符时停止定位。旧 GET B/search 仍可用 |
| 单段引用 | POST B/context/preview 和 POST B/tasks 可带 reference_passage，包含 chapter_id、revision_id、paragraph_id。仅限目标章之前、截止范围内的生效定稿，不与同章 reference_chapter_ids 共用。遵守视角与排除项。版本或可见段落失效返回 409，越过截止章、重复选章或必要内容超过容量返回 422。预览、入队、执行前重验，引用本身不触发任务 |
| 个人回收站 | GET /me/trash 的 kind 取 project、chapter 或 asset，可选 q 按标题检索，cursor、limit 分页。仅本人已删除和待启用条目，含 deleted_at、is_deleted、lock_version，不返回正文。作品另列主线可见章数。章节仅限可访问作品主线，含项目、分支、order_version 和 can_restore。原卷失效须先恢复并启用原卷。GET /projects?trash=true 仍只列已删除作品 |
| 恢复与启用 | 作品 P、章节 C、素材 /resources/{id} 分别 DELETE 原路径，依次 POST 同路径的 /restore 和 /enable。恢复仅清除删除标记。中断后重新读取，待启用项只发 /enable。作品和素材可附带双引号的 If-Match 锁版本，章节必须使用目录版本，下一步取上一步响应的新版本。错版返回 412。作品恢复关闭外发，删除素材撤销作品授权，恢复后须重新 PUT grants。原修订保留，失效证据不自动恢复 |
| 目录与批次 | GET B/chapter-operations 分页读取历史。分析和批量审稿分别取 analysis/preview 与 reviews/preview 的 preview_hash，绑定章稿范围、模型执行版本和外发授权。确认时重算，入队前再次核验授权摘要。换版返回 409 stale_preview，不写任务或分析项。GET /studies/{study_id}/manifest 按需读取原件边界 |
| 分析进度 | GET T/items 按页返回各章状态。revision_seq 为分析所用修订序号，proposal_count 为当次提取数，missing_evidence_count 为其中未找到连续原文引文的条数。三项均可为 null，未知或失效不能当成零。同版复用限当前分支、相同配置且创建时已存在的结果。章节改稿后旧统计不再作为依据。失败原因取 GET T 的 queue_reason，不从单章推断 |
| 失败复核 | 读取 GET T 和 GET T/trace 的执行代次、节点轨迹及已有输出。复核后按可用动作提交 POST T/actions，action 取 retry_node，expected_generation 取当前执行代次。仅当预置流程只剩一项审核时指明该项。外部请求未决不能自动重发 |
| 备份计划 | 仅管理员可读写 /admin/policy。GET 返回 backup_configured（已指定独立的备份目录，未检测磁盘写权限）和 backup_time_utc。PATCH 支持两位小时及分钟的 UTC 时间，默认 00:00，非法时间返回 422。只改 retention 不重置时刻。目录路径由部署端管理，注销预览只返回保留份数 |
| 整站备份 | POST /admin/backups 使用 Idempotency-Key 提交手动备份，未配置独立目录返回 503 backup_not_configured。GET /admin/backups 分页读取 created_at、verified_at 和 entries。首项 status 为 queued、failed 或 verified。仅 verified 且有校验时间时显示恢复点预览，automatic 区分自动和手动，files 为附件数。恢复由部署者离线执行 |
| 记忆与人物 | GET B/facts 可传 status 和 source_revision_id，batch_allowed 标明可批量审核的候选。POST B/facts/batch-decisions 必须带 X-CSRFToken 和 Idempotency-Key，缺幂等键返回 422 missing_idempotency_key。请求体传 status（accepted 或 rejected）和 1～100 个含 fact_id、lock_version 的 items，重复 ID 返回 422，版本或策略失效返回 409，失败整批回滚。同键同内容返回原结果。单条决定也可传 lock_version。GET B/entities/{entity_id}/knowledge 查询有效认知 |
| 交接和连载 | GET C/handoffs 和 GET B/releases 分页读取历史。交接保存可带 revision_id 与 lock_version，首次创建传 0，决定可带 lock_version。队列 finalized_ids 标明当前定稿范围 |
| 任务通知 | POST /me/notifications/{notification_id}/read 保留首次已读时间。GET T/answer 回看原问题、截止章、人物视角与证据，仍须通过归属及版本检查，不触发模型 |

## v1 实现说明

以下为当前服务端的调用约定。后文保留规划中的接口意图。实际采用 HTTP 操作与状态码以[生成快照](./api/openapi-v1.json)为准。示例中缩写 ID 均需换为服务端 UUID。

| 操作 | 调用与版本要求 |
| --- | --- |
| 身份和连接 | 先 GET /auth/csrf。登录后更新 X-CSRFToken。新建连接前先 POST /connections/models，提交地址、protocol 和 secret 预览目录，不创建数据库记录。选择目录模型或手动填写模型名后，POST /connections 一次保存地址、协议、密钥和模型配置，model_name 必填并返回 model_profile_id。已有连接可用 GET /connections/{id}/models 拉取目录，再用 POST /connections/{id}/profiles 添加其他模型。可选 protocol，缺省为 openai_compatible。支持 openai_compatible、opencode_go、openai_responses、anthropic_messages、google_generative_ai、google_interactions、google_vertex、pi_messages。作者填写 API 基础地址，服务端依协议请求 /chat/completions、/responses、/v1/messages（Anthropic 基础地址已含 /v1 时请求 /messages）、/models/{model}:streamGenerateContent、/interactions 或 /publishers/google/models/{model}:streamGenerateContent。Google Vertex 仅指 API-key express mode，基础地址使用 aiplatform.googleapis.com/v1；Google Interactions 的 Gemini API 示例基础地址为 v1beta，也可使用配置好的 Vertex Interactions 基础地址。OpenCode Go 另带 x-opencode-client、User-Agent 和 x-opencode-session，Google Interactions 带 Api-Revision 并通过 alt=sse 返回事件流，Pi Messages 使用 /messages。改址或改协议须 PATCH /connections/{id} 带 lock_version 与 endpoint，再 POST /connections/{id}/authorize 提交当前 endpoint、protocol 和 endpoint_version。改址和重新授权的响应均包含 protocol。测试请求带 Idempotency-Key，计入本人用量 |
| 单价和凭据 | 添加模型配置时可选填每百万 Token 的 input_price、output_price。单价非负，最多 24 位数字，含至多 10 位小数。填价须提供三位大写 currency。更换地址、协议或密钥会清除旧凭据、授权和测试时间，未传新密钥即留空，须重新授权当前版本。Anthropic 使用 x-api-key 与 anthropic-version，Google Generative AI、Interactions 和 Vertex express mode 使用 x-goog-api-key，其余四种协议使用 Bearer Authorization。Vertex ADC、账号 OAuth、Azure deployment/api-version 和 Bedrock AWS 签名不属于本版连接契约 |
| 作品外发 | 作品默认关闭。PATCH P 提交 external_allowed。关闭个人总开关会覆盖作品开关。重新开启不会复活已作废的授权快照。词段、分析、问答和拆书仍按各自的选择范围检查 |
| 保存和目录 | GET C/draft 返回 ETag。PUT C/draft、POST C/finalizations 和候选采纳附 If-Match。增删选区锁使用 C/protected-ranges 系列与草稿 ETag。卷章修改、删除、恢复与启用的 If-Match 使用带双引号的 order_version，发布队列使用自己的 etag。目录恢复后需单独启用 |
| 任务 | POST B/tasks 传 model_profile_id 等字段，写章返回 202，第一条 queued 事件序号为 1。GET B/tasks 可用 kind 和 status 过滤，GET T 读候选与 waiting。POST T/actions 带 expected_generation 与 action。confirm、pause、resume、cancel、retry_node 按当前状态执行。uncertain 禁止自动重发 |
| 手写与候选 | POST B/suggestions/{id}/apply 使用 start、end 选候选字符范围，mode 取 append 或 replace。reject 可拒绝。采纳产生新草稿，定稿另调接口。POST B/context/preview 与写章使用同一请求结构。可选 world_ids、scene、entity_ids、story_time、fact_ids、viewpoint_id、asset_ids 和 excluded_ids |
| 记忆与故事 | POST B/facts 可带 source，核对生效定稿、段落与引文。POST B/entities/{id}/state 使用 source_id、valid_from、valid_to、state_json 和 title，区间左闭右开。GET 支持 at。剧情线关联和伏笔记录分别使用 B/plotlines/{id}/outlines 和 B/foreshadows/{id}/events |
| 流程 | POST /workflows/import 导入后禁止直接运行。POST /workflows/{id}/bind 传 bindings，按导入节点的 bindings 清单补齐本人的标识与条件值，返回新版本。记忆节点 operation 为 read 或 propose，后者只以当前已定稿原文创建待审提案。技能试用 POST /skills/{id}/test 和流程调试只使用作者指定样本 |
| 用量 | GET /me/usage 可传 from_date、to_date、task_id、model_profile_id、project_id。group_by 可取 model、project、task，省略时只返回合计与时区。按作品查询限主线。连接测试只归本人，按作品或任务筛选时排除。金额按币种及 provider、estimated 分列，缺价计入 unknown_amounts。零值有效。费用仅统计 |
| 创作统计 | GET P/statistics 使用个人 timezone，默认 UTC。可传 from_date、to_date，或 days 为 1～31，配可选 to_date 返回含结束日、空日补零的 daily。范围只过滤字数增量和模型用量。today_delta、today_net、week_net、month_net 固定按当前日历计算，周一为一周起点。draft_chapters、review_chapters、inventory_words 分列草稿、当前版本待审候选章和未发布定稿字数。PUT P/goals 使用 period、metric、target，日、周、月和完本字数目标分别为 daily、weekly、monthly、total，target 留 null 清除 |
| 迁移 | POST /me/exports 的 include_books 与 include_library 默认为 true，include_study_source 默认 false。新包 v3，兼容 v2。整书导出用 POST P/exports 且 format 为 backup。上传预览使用 multipart 的 file，提交带 Idempotency-Key。恢复同名作品时新增独立副本，模型与文风需重新确认 |

### 个人模型配置

SD-23、24，A10、U12。沿用个人会话、写请求 CSRF 和有效连接归属检查。字段类型见 [ModelSettings 与 ModelProfileInfo](./api/openapi-v1.json)。

- POST /connections 和 POST /connections/{connection_id}/profiles 可附 settings 对象。省略时保留原请求行为，后者继续要求 Idempotency-Key，同名模型复用原配置。GET /connections 的 profiles 逐个返回 id、lock_version、model_name、单价、币种和 settings。旧配置读回默认值。
- PATCH /connections/{connection_id}/profiles/{profile_id} 提交 lock_version、完整 settings 和 Idempotency-Key。settings 内省略的选项恢复默认值。只修改该模型的设置，保留名称、单价、密钥、地址和授权。返回更新后的 ModelProfileInfo。值未变时版本不变。单改别名只递增编辑版本，保留连接测试时间、预览和历史任务的有效性。其余设置变化更新执行版本并清空测试时间。先验本人、有效父级和现有地址授权，再做同键重放和基准检查。跨账号或父级不匹配返回 404，未授权返回 403，版本过期或同键异参返回 409，缺少幂等键、未声明字段和不兼容选项返回 422。不生成任务或 SSE 事件。幂等键要求按模型编辑操作识别，账号 PATCH /me 仍只要求会话和 CSRF。
- POST /connections/{connection_id}/test 可用查询参数 profile_id 指定该连接下的模型，省略时沿用原默认选择。测试只发送合成文字，复用当前配置、计量和重放规则。更换接口协议会关闭不兼容的选项，标准思考预算不足时改成不指定，按原流程重新授权。

| settings 字段 | 约束和执行方式 |
| --- | --- |
| alias | 默认空，去除首尾空白后最多 60 个可打印字符。用于显示、搜索，模型请求和用量仍用 model_name |
| context_window、max_tokens | 默认 null。取值为 1～2147483647 的整数。同时填写时最大输出小于窗口。输入按字符估算，包含本地及原生搜索工具声明、历史和当前模型实际回放的思考块，另预留明确指定的最大输出。超出时以 required_context_too_long 阻止发送，保留原任务的上下文限制 |
| thinking_levels、default_thinking_level | 支持 off、minimal、low、medium、high、xhigh、max，去重由调用方负责，服务端拒绝重复并按此顺序排列。默认空列表、不指定强度。选择后缺省取首个已选等级。有非 off 等级时还可选 omit 省略思考参数 |
| thinking_protocol、reasoning_effort | legacy 为标准，adaptive 为自适应，作用于 Anthropic Messages。标准思考启用时最大输出须超过 1024。Chat Completions 与 OpenCode Go 可设 auto、send、omit。自动在非 off 档发送，强制发送时 off 映射为 none，不发送时忽略该参数。无默认档或选择 omit 时均不发送 |
| supports_images、supports_documents、available_for_subagents | 分别标记图片输入、PDF 输入和允许作为子任务候选。均默认关闭，独立于文件上传、自动调用策略、绑定和外发授权 |
| native_web_search、fast_mode、allow_empty_thinking_signature | 默认关闭。原生搜索限 Responses 和 Anthropic Messages。Fast 仅对 Responses 请求 priority 档。Anthropic Messages 的本轮工具往返按原序回放签名思考（含空文本）和 redacted_thinking。无签名的普通思考须显式开启回放，限同一模型执行版本。其余协议提交不兼容开关返回 unsupported_model_option |

提交模型任务时，服务端在同一事务内锁定相关连接和模型，复核执行版本并写入任务、派发事件和幂等回执。先提交的执行配置变更使旧确认返回 409，后到的编辑等待入队事务结束。若在入队后、领取前修改执行配置，Worker 将旧任务标为 `stale`，不会外发。

### 新书连续策划与确认建书

下表 D 为 `/api/v1/me/book-discussions`，R 为 `D/{task_id}`，仅当前作者可访问。所有 POST 均校验会话和 CSRF。除只读预览外，写入还要求 `Idempotency-Key`。同键同参返回原回执，同键改参返回 409。仅在作者主动核对时重用原键。依赖 [0005 任务归属变更](./03-数据库详细设计.md#5-作品拆书与个人策划任务的归属约束)。发送时若旧任务归属约束阻止写入，返回 `409 discussion_upgrade_required`，`retryable=false`。本轮未入队、未调用模型、未占用幂等键。保留问题，[升级数据库](../README.md#已有库增量升级)后由作者主动重发。其他冲突不使用此错误码。

| 操作 | 输入与结果 |
| --- | --- |
| `POST D/context/preview` | 同发送结构，仅读取本人数据，不入队、不调用模型。返回 `covered/summary/before_chars/after_chars/limit/context_hash`。可修改 `summary`（最多 4800 字符）再预览，确认时带回相同参数和摘要校验值 |
| `POST D` | 确认本轮外发。必填 `question`（非空，最多 20000 字符）、`model_profile_id`、`endpoint_version`、`profile_version`。可传 `previous_id`、`draft` 和 `locked`。无需作品、分支、书名或其他作品资料。202 返回 `task_id`，仅登记个人任务 |
| `GET D` | 本人未建书对话的末轮，按创建时间倒序。`cursor` 默认 0，`limit` 默认 50、范围 1～100。返回 `items` 与 `next_cursor`，列表项含末轮任务 `id`、末轮问题前 80 字符 `question`、状态 `status`、首问前 80 字符 `title` 与末轮开始时间 `created_at`。分支从分支首问起算，旧记录缺少标题时批量查找首个已完成问题 |
| `GET R` | 返回 `id/status/question`、已完成的 `turns`（问题、回复与 0～3 个备选）、`draft/locked`，以及可空的 `next_id/project_id`。另含代次、快照序号、已显示正文、模型、预算与纪要、排队原因、检索及各次调用用量。已完成轮附 ID 和可选的 follow_up。题干 prompt 长 1～300 字符，options 为 2～6 个去除首尾空白后非空、互异的字符串，每项最多 120 字符。未完成记录 `interrupted` 仅供回看，待发问题 `questions` 不自动发送 |
| `POST R/queue` | 提交 `expected_version` 和 0～5 条 `questions`，每条 1～20000 字符。返回列表与递增的 `queue_version`。仅末轮可更新，过期返回 409。下一次发送可指定 `queued_index` 和 `queue_version`，送出时才移除选中项，其余随新轮保留 |
| `POST R/stop` | 传 `expected_generation`。停止排队、运行或暂停的本轮。核对过服务商记录后可结束 `uncertain`。返回 `status/generation`。已取消可重复确认，代次错误或已完成返回 409。无需仍授权外发 |
| `DELETE R` | 必须带本人会话、CSRF、`Idempotency-Key` 和列表项 `lock_version` 对应的 `If-Match`。仅可删除尚未建书的末轮及其私有连续轮次。排队、运行、暂停或结果不明的末轮会在事务中取消后删除。返回 `removed_ids`。版本过期返回 412，非末轮、已建书或并发状态变化返回 409，跨作者与已删除资源返回 404。同键重放返回原回执；更换幂等键不会重复删除 |
| `GET R/events` | 本人任务 SSE，支持 `Last-Event-ID`。复用排队、开始、增量、用量与终态事件。断线仅重连读取，收到终态再读取 R 的已校验结果 |
| `POST R/confirm` | 仅已完成的末轮可确认。沿用 `ProjectIn`，此时才要求非空书名（最多 200 字符），可传题材、简介、语言、封面、正整数 `word_target` 与 `guide`。201 返回 `Book`。一次事务保存作品、主线、作者确认的引导资料、已填的全书大纲、分卷大纲及章节细纲。不会生成正文、事实或作品外发授权 |

手写消息和当前轮的点选回答均由作者直接授权发送。Web 先调用只读范围预览，校验通过后带相同请求、context_hash 与幂等键提交。作者也可选择先查看预览再确认。点选仅将题干和选中回答或选定方向的标题与正文作为 question，不夹带未发送的手写输入，不消费待发项。自由作答时历史回复附带题干。未选项和列表标题不作为额外上下文。客户端不解析模型文字中的命令或链接。无效的结构化选项按无效输出处理，不更新草案。

草案是字段名到字符串的映射，可包含书名、题材、作品简介、创作语言、目标字数和[五步引导的 12 项](../apps/lullomi-web/src/features/books/planning.ts)，每项最多 10000 字符。续聊省略草案则继承上轮内容。锁定项须属于本轮草案，Worker 跳过模型对这些项的改动。建书时仅保存作者提交的核对值，引导资料只取 12 项，非空项拼接后最多 60000 字符。
删除对话时只回收当前末轮向前连接的会话轮次。被另一个分支或已建作品引用的已完成轮次保留为隐藏历史，可继续用于该分支；最后一个引用消失后才回收。用量记录保留，已删除会话的事件与通知不再可读。

续聊或建书先锁作者再锁末轮。默认 `mode=continue` 接受已完成、已失败、已取消的末轮。`fork` 从本人任一已完成轮分支，保留原后续。`steer` 在同一事务停止排队或运行的末轮并登记重写后的完整问题，失败时原任务不变。并发续聊和建书仅一个成功，过期返回 `409 discussion_changed`，状态不符返回 `409 discussion_pending`。账号禁止外发或地址未授权返回 403，跨账号返回 404，目标换版、外发内容与预览不符或旧回复授权失效返回 409。排队已满返回 429。外部结果不明保留 `uncertain`，不自动重发。

新书对话的预览和发送都从模型管理读取配置。`profile_version` 取所选模型的 `lock_version`，仅有别名变化时允许沿用旧版本。`limit` 按 `context_window` 减去明确设置的 `max_tokens` 计算，未设置窗口时采用原默认 64000 字符。按字符估算输入，具体 Token 数以服务商为准。`compact=true` 手动整理早期问答。自动压缩在接近预算时触发，保留原历史、当前草案和锁定项。即使不带历史也无法容纳时返回 413。选择 `tools=true` 时，最多三轮只读检索、四次模型请求。旧客户端未传工具、压缩和预览校验值时仍可按默认方式连续对话。

新请求省略 `context_chars`。旧页面若显式发送该字段（原范围 4096～120000 的整数），仅允许找回本人在原路径下的已提交请求。

- 旧页面直发重试会先重新预览。服务端只返回本人可见、能用原提交回执和完整请求指纹核实的历史预览。没有匹配的快照返回 422。
- 提交时必须复用原幂等键。原参数和 `If-Match` 一致才返回 202 和原 `task_id`。同键异参返回 `409 idempotency_conflict`，原对话已删除返回 404。未使用的键配旧预算返回 422，不占用该键，也不创建任务。此时应刷新页面后重新预览。
- 省略该字段的重试也能匹配旧版序列化补入默认值 64000 的回执。非默认旧预算须原样传回。两种重放都不会再次外发。

读快照后以 `last_seq` 订阅。只将同代 `delta.data.text` 追加到 `partial`。收到 `tool_completed` 重置片段并显示工具、轮次、命中数。收到 `queue_changed`、`usage`、状态或终态事件后重读快照。已完成回复以校验后的 `turns` 为准。旧版原始模型分片不回放。

### 写作与资源接口补充

以下 B 为 `/projects/{project_id}/branches/{branch_id}`，C 为 `B/chapters/{chapter_id}`，T 为 `B/tasks/{task_id}`。所有路径都在 `/api/v1` 下。下表的任务提交、版本恢复、字段升级、提案组合、候选合并和提案决策均需携带 `Idempotency-Key`。同键改内容或 `If-Match` 返回 409。写请求携带会话 Cookie 和 `X-CSRFToken`。

| 入口 | 输入、返回和失效条件 |
| --- | --- |
| `PATCH /me/preferences`、`PATCH P` | 个人 `default_model` 为本人已授权模型 UUID 或 null。个人 `auto_trigger` 中的 `preset` 取 conservative、balanced、smart，指定预设后重建开关，单独传 `switches` 只修改所给布尔值。作品的 `auto_trigger` 逐项设 inherit、on、off。`GET P` 返回实际设置、覆盖、模型与外发状态。旧 `PUT P/memory-policy` 的 `extract_after_final` 同时控制两项提取，开启时须显式指定模型。 |
| `POST C/assistance` | 带幂等键及 `base_revision_id`、布尔 `composing` 和 `event`。idle、paragraph 必传码点 `cursor`，chapter、before_final 不传。200 返回 `features` 及 `task_id`，跳过时 ID 为空并给出 `reason`。相同版本、触发条件和权限合并派发。组词期、无模型或禁外发时零调用，基准过期 409。 |
| `POST C/proofreading` | 传 `base_revision_id`，200 返回 `revision_id`、`items` 和 `truncated`。最多 500 个码点范围，检查重复标点、配对符号、行尾空格。无模型、无写入。 |
| `POST /workflows/presets` | 传 `mode`、`collaboration`，可选标题、作品、规划开关、审核人、检查项和暂停点，200 返回个人流程版本。使用 `workflow_version_id` 另行预览和授权。无效组合 422。关闭审核时预览返回 `disabled`，必经确认依赖缺失时拒绝执行。 |
| `POST B/outline-proposals` | 提交 title、mode 和 Idempotency-Key。自由提案用 free。引导用 wizard，可传 guide 并留空 body。guide.step 为 0～4，fields 可含 0～20 项，每项的键和值都不能为空，locked 只能引用 fields 中的键。空 fields 表示作者已清空全部引导字段。引导锁定在编辑器内生效，另存待审提案，返回 proposal.guide，不改写已采纳的大纲 |
| 已有作品对话策划 | mode=dialogue 传 body 和 model_profile_id，使用三方案时加 discussion，包含 endpoint_version、profile_version 以及可选的 source 对象（id、lock_version）。返回 task_id。连接、模型配置变化或来源过期返回 409，跨书拒绝。对话、滚动细纲、组合重做均在入队时复核本次读取的目标，换版返回 409 target_changed。Worker 复核来源，只发送本轮问题及指定的单份参考正文。一次生成三个标题和正文各不重复的方案，输出格式错误时不写半组提案。省略 discussion 沿用单提案模式 |
| `POST B/outline-proposals/compose` | 传 `title` 和 1～30 个有序 `parts`。每项带 `item_id`、`lock_version`、唯一 `label`，可选 `start`、`end`、`locked`。可组合自由、向导、对话提案，来源锁向下保留。返回 200 与待审方案，不请求模型。旧来源变更返回 409 |
| `POST B/outline-proposals/{item_id}/regenerate` | 传当前组合的 `lock_version`、`labels`、`instruction`、`model_profile_id`。仅发送指定片段和锁定约束。返回 202 与 `task_id`。重做结果保留未选片段，另存待审方案。未知标签 422，锁定或过期 409。普通对话、滚动细纲和二次组合在采纳时复核授权。历史 AI 提案缺少来源任务时只供回看 |
| `POST /workflows/{version_id}/simulate` | 传 `node_id` 和 `prior`，键恰好为节点引用的上游 ID。条件或人工确认返回 200 与 `mode=isolated`、`state`、`matched`。多余或缺失输入 422，未重新绑定 409。无需幂等键，无模型调用和业务写入 |
| `POST C/suggestions/merge` | 提交 `base_revision_id`、有序 `parts`、可选 `target`、`separator`、`finalize` 与草稿 `If-Match`。返回 200 与 `draft`、可空 `finalization_id`、`extraction_task_id`。重复提交复用回执。过期 ETag 为 412，跨章 404，候选过期、撤权或锁变更 409 |
| `GET /admin/policy`、`PATCH /admin/policy` | 仅管理员读取 `recommendation`，含可见 `cpu_cores`、`memory_mib`、建议 `resource_profile` 与 `worker_limit`。切换 A、B、C 默认分别取 1、2、8 个在途任务，可同时显式指定 1～8 覆盖。保留原档时保留原限额，建议值允许为空 |
| `POST B/outline-batches` | 指定 1～30 个不重复的 `chapter_ids`、`instruction`、`model_profile_id`。返回 202 和 `task_id`、待生成的 `selected`、锁定保留的 `preserved`。已锁章节只作约束。模型返回越界或缺章时整批不产生提案。`GET B/outline-proposals` 读回逐章差异，`POST B/outline-proposals/{id}/decisions` 逐条接受、跳过或恢复。基准变化返回 409。全程不写正文 |
| `GET B/outlines/{id}/versions` | 按新到旧分页。`GET …/versions/{version}/compare?to=2` 返回两个版本和统一差异。`POST …/versions/{version}/restore` 带当前 `lock_version`，追加标题和内容版本。保留当前关联，锁定项或过期基准返回 409 |
| `GET B/entity-types`、`GET/POST B/entity-types/{id}/versions` | 列出各类型最新版或读取指定类型历史。用最新版本 ID 加 `world_id`、`name`、`schema_json` 新增版本，旧对象维持原模板。`POST B/entities/{id}/upgrade` 指定 `target_type_id`、`lock_version`，可传 `rename` 和 `defaults`。拒绝跨类型、字段冲突、类型不符和覆盖原值 |
| `GET B/resources/search?q=关键词` | 只搜索授予本书的资料。返回资源 ID、校验值、页码、段落号及匹配片段。个人库 `GET /resources?q=关键词` 另可按标题和标签检索。`POST B/resources/{id}/analyze` 带 `model_profile_id` 和可选 `query`。`mode=organize` 的整理建议在任务详情 `resource_proposal` 中，`mode=plot` 生成有来源的剧情提案。两者需作者另行保存或接受 |
| `POST B/context/preview`、`POST B/tasks` | 写作可指定 `reference_chapter_ids`、`through_chapter_id`、`asset_ids`、`asset_query` 和 `context_chars`。以当前稿件和必需约束为先，获准的匹配片段按关键词命中和章节先后排序，最多保留 50 段。默认 64,000 个序列化字符，可设 1,024～1,000,000。预览返回 `characters`、`truncated`、`omitted_passages`、`reason`，不等同于供应商 Token 数。提交可回传 `context_hash` 校验预览后是否更换资料、审稿检查项、连接或生效模型设置。校验涵盖候选、备用、启用的流程节点与临时覆盖。提交或入队复核失败返回 409 stale_context，需重新预览。必需输入过长或锁定与排除冲突返回 422。工作流会在每步调用前检查组合后的实际输入 |
| `GET T/coverage` | 读取已完成的分析清单、复用数与 `active`。逐章状态另见 `GET T/items`。更换原文或重排后检查历史结果的有效性，旧清单不再作为当前覆盖证明 |
| `POST /workflows/{version_id}/submit` | 站内审核通过后出现在 `GET /public/workflows`。`POST /public/workflows/{public_id}/install` 创建个人副本，接收方在 `POST /workflows/{version_id}/bind` 单独绑定。Agent 提示词只允许纯文本与 `{{ instruction }}`、`{{ draft }}` 或已映射的变量名，变量值不会再次作为模板执行 |
| `POST /me/restores/preview` | 另列 `duplicate_notes`、`duplicate_studies`、`pending_styles` 和 `requires_binding`。不带作品时文风恢复到 `GET /style-proposals`，需重新选书批准。审核记录作为私人笔记保存，按 `GET /resources?kind=review_history` 读取。未采纳的跨站滚动章纲与资料提案仅供回看 |

**协议适配**　模型连接通过 `protocol` 选择传输格式。八种协议均归一化为内部文本、工具调用与 Token 用量结构，Agent 工具仍按原白名单、调用预算与历史校验执行。同一响应外层和协议容器内层都存在用量对象时按字段合并，内层有效字段优先，内层缺失、无效或空值保留外层有效值。Google Generative AI 和 Vertex express mode 采用 API key 认证及 SSE GenerateContent。Google Interactions 使用 `input`、`tools`、`generation_config` 和 `interaction.created`、`step.start`、`step.delta`、`step.stop`、`interaction.completed` 事件。OpenCode Go 采用 OpenAI Chat Completions 请求体，并以当前任务 ID保持会话关联。Pi Messages 使用 `context.messages`、`options` 和 `start`、`text_delta`、`toolcall_*`、`done` 事件。Vertex ADC、Codex/ChatGPT 专用 OAuth、Azure deployment/api-version 和 Bedrock AWS 签名不在当前连接契约范围。流中断或服务端在请求后返回不明确结果时记录为 uncertain，不自动重发或改用备用协议。

**连接测试回执**　`POST /connections/{id}/test` 收到 Chat Completions 或 OpenCode Go 的非流式响应时，首个选项的 `message` 为 `null` 或其他非对象值会返回 `502 invalid_response`。若流中断或解析异常导致结果不明，回执保留 `uncertain`，接口返回 `502 model_error`。两种情况均记录已收到的用量。目标与权限未变时，同键重放返回原状态码和错误码，不再外发。

**光标续写和反馈**　手动写章时，`cursor` 与 `selection` 互斥，当前草稿只发送光标前内容，候选绑定插入位置。传 `feedback_suggestion_id` 和新指令可基于同章、同版、同范围、同排除条件、同一模型的待审候选再写。上下游都不接受流程、备用或分候选模型，最多八轮反馈。来源失效返回 409，范围限制见 [AI 设计](./05-AI核心与工作流.md)。

**选区和多稿采纳**　`selection`、`target` 与候选片段偏移均以 Unicode 码点从 0 计，左闭右开。LF 占一个码点。草稿坐标取 `plain_text`，候选坐标取 `candidate_ref`。写章预览返回过滤后的 `draft`。使用 `selection=[start,end]` 时只传选中草稿，附加资料按授权另计。选区不可为空、越界、落入锁定或排除范围，不可另引本章或同时运行记忆提取节点。提交时回传最新 `context_hash`。

`GET T` 的候选包含 `selection` 和 `adoption`。合并的 1～100 个片段各带 `suggestion_id`，可选 `start`、`end`。仅接受同章同基准待审候选。`separator` 可为空串、空格、一个或两个 LF。无选区时省略 `target` 表示追加，等长坐标表示插入。选区任务要求目标与选区一致，否则返回 `409 selection_changed`。误用旧单稿采纳返回 `409 selection_merge_required`。一次合并仅创建一个新草稿版本。`finalize` 默认为 `false`，只有作者明确传布尔值 `true` 才同时定稿。启用定稿后提取时独立排队，始终不触发下一章。

**定稿后补提取**　`POST C/finalizations` 和 `POST C/suggestions/merge`（`finalize=true`）成功时返回定稿 ID。关闭提取或缺少模型时 `extraction_task_id` 为空。授权或模型检查未通过时可另带 `extraction_error` 说明原因。作者已有 20 项排队且提取已获授权时，定稿仍返回 200，回执包含 `extraction_error=author_queue_limit` 和失败提取任务的 `extraction_task_id`。该任务没有派发项，作者收到失败通知。

同键重放保留当时的回执。以 `GET T` 查询当前状态，按 `allowed_actions` 向 `POST T/actions` 提交 `{"action":"retry_node","expected_generation":1}`，代次取当前值。仍满额时返回 429，名额释放后可沿用重试键。重新入队复核有效定稿、开关、模型和外发权限。定稿已撤销或被替换时返回 409，禁止外发时返回 403。

导出 TXT 或 Markdown 时先验证重新解析后的章名和正文。仅在普通标题或正文章号会造成歧义时添加 `【章节】` 标记，遇到同名标记则选未占用的编号。章节标题须为单行。使用结构化作品包保留版本、定稿和设定。

## 1. 约定

- 同源接口前缀为 /api/v1。下表 P 代表 /projects/{projectId}，B 代表 P/branches/{branchId}，C 代表 B/chapters/{chapterId}，T 代表 B/tasks/{taskId}。账号级路径从前缀直接展开。标识符不表达访问权。
- 会话认证，修改请求附 CSRF 证明。服务端确定创建人、修改人和删除人，事务内传递操作身份。接口只读返回必要审计信息，不接受客户端覆盖身份或时间。启用、停用、删除和恢复须分别校验权限、父级和并发版本。服务端从会话获取作者，逐层校验路径、文件、任务和引用归属。列表返回 items 与可空 next_cursor。时间使用带时区的 ISO 格式，金额用十进制字符串并附币种与依据。
- GET 草稿返回 ETag，保存、定稿和采纳携带 If-Match。会产生模型调用、导入、快照、审批或恢复的请求带 Idempotency-Key。同一作者、路径、动作和键对应相同内容时返回已有结果。键被不同请求体重用返回 409。重放成功操作先查原结果，再判断是否需要执行新写入。
- 常规查询和更新返回 200，创建对象返回 201，后台任务返回 202 与 task_id，取消或撤销按当前状态幂等处理。错误返回 code、message、request_id、retryable，可选 details。不得在错误体、代理日志中包含密钥、书稿或模型原始响应。
- API 返回 `X-Request-ID`，业务错误体的 `request_id` 与其一致。`X-Frame-Options: DENY` 禁止嵌入。任务的 `queue_reason` 中 `worker_limit` 表示全站满载，`author_worker_limit` 表示本人已有 2 项运行中。等待期间无需重复提交。

## 2. 路径与动作

同一行多个动作按顺序对应。括号内为关键输入或前置条件。list、detail、修改通用资源时分别使用集合 GET、带 ID 的 GET 与 PATCH。删除已有作品先进入回收站。

| 方法及路径 | 核心契约 |
| --- | --- |
| POST /auth/register、/auth/login、/auth/logout | 按站点策略注册和登录。返回账号状态与是否需邮箱验证。退出前客户端处理未同步内容 |
| POST /auth/verify、/auth/recovery、/auth/reset | 处理一次性验证及恢复。未验证邮箱不能直接找回账号 |
| GET /me、PATCH /me/preferences | 读取账号与能力，更新个人模型、自动触发、主题、布局和设备偏好 |
| GET /me/devices、POST /me/devices/{id}/revoke | 列出本人设备，后续提供指定设备撤销及清理回执 |
| GET /projects、POST /projects | 只列本人作品。创建传 title，可选 genre、synopsis、language、cover_base64。返回 201 和 project_id、main_branch_id、cover_id。可带 Idempotency-Key，同一作者同键同参重放原回执，异参返回 409 |
| GET/PATCH P、DELETE P、POST P/restore、POST P/enable | 读取和更新作品设置、主笔与审稿预选、自动调用覆盖，移入回收站，恢复后单独启用作品 |
| POST P/imports/preview | multipart 字段 file 上传 UTF-8 的 TXT 或 Markdown。返回 id、file_id、mode 和 chapters。未提交的预览有效期为 24 小时。缺少 expires_at 的旧预览按预览创建时间加 24 小时计算。到期即拒绝比较和提交，返回 409 invalid_preview，无需等待维护任务 |
| POST P/imports/{job_id}/commit | 必须带 Idempotency-Key。提交 chapters 和可选的 finalized_count，成功返回 200、chapter_ids、status 和 operation_id。保留原件，不自动启动分析。回执不明时只用原键、原路径、原请求体重放，核对前禁止取消或回收作品 |
| DELETE P/imports/{job_id} | 默认只取消预览，释放未被引用的原件。可选查询参数 discard_empty=true 还要求 If-Match 为带双引号的作品锁版本，缺失或不匹配返回 412。只允许同时回收目录未变化、无内容且无其他预览的首次导入空书。按作品、分支顺序加锁后复核。剧情线、伏笔、文风、素材授权、写作目标、记忆策略等作者资料和设置均阻止回收。被拒后可不带 discard_empty 单独取消预览。已有内容返回 409 project_changed，已提交返回 409 import_completed |
| DELETE P/imports/cancel-empty | 取消首次导入预览请求失败前创建的新书。必需 If-Match 为带双引号的作品锁版本，按作品、分支顺序加锁并复核作品仍为空。已有章节、其他导入预览或作者资料时返回 409 project_changed。仅确认仍为空后才移入回收站 |
| GET B/chapters、POST B/chapters、PATCH C | 按卷分页、创建章节、修改标题与排序，保持章 ID。建章回执不明时保留 client_chapter_id、Idempotency-Key 和请求体。同一新章的非空手写 initial_text 只记一次创作量 |
| GET C/draft、PUT C/draft | 读取及提交结构化正文，返回当前 revision_id、lock_version、word_count 和 ETag |
| GET C/revisions、POST C/revisions/{id}/restore | 版本列表含时间、来源及差异入口。恢复返回新的草稿版本，保留旧定稿 |
| POST C/finalizations、POST C/finalizations/{id}/revoke | 确认 revision_id 或撤销指定定稿。返回当前有效版本与可空 extraction_task_id |
| POST B/snapshots、POST B/snapshots/{id}/preview、POST B/snapshots/{id}/restore | 建立整书快照，列出差异和依赖缺口，按已核对的预览版本恢复 |
| GET B/search、GET B/entities/{id}/state | 输入关键词或章节、叙事位置和视角，返回可见证据、状态和未知项 |
| GET/POST B/entities、B/outlines、B/plotlines、B/foreshadows | 列表及建档。修改带版本，受锁定项需作者解除或明确处理 |
| POST B/context/preview | 传目标章、基准版本、任务类型、视角、锁定与排除引用。返回获准资料、逐节点配置、有效模型与字符容量 |
| POST B/tasks、GET T、GET T/events | 创建任务、取当前状态和输出引用、从指定序号恢复事件 |
| POST T/actions | action 为 pause、resume、confirm、retry_node、rewind、skip、cancel。带 expected_generation 和相关 node_id，旧操作返回 409 |
| POST B/suggestions/{id}/apply | 提交选中片段和基准版本，返回新草稿。定稿由作者单独确认 |
| GET B/reviews、POST B/reviews/{id}/decisions | 查看问题、证据与原文版本，处理修复建议、忽略或登记例外 |
| GET B/facts、POST B/facts/decisions | 查询候选和有效事实，按条返回接受、修改、拒绝或需人工审核的结果 |
| GET/POST /resources、PUT /resources/{id}/grants | 私有素材、来源与被授权作品集合。变更后重新校验待发送的引用 |
| POST /connections/models、POST /connections、GET /connections/{id}/models、POST /connections/{id}/profiles、POST /connections/{id}/test | POST /connections/models 使用未保存的地址、协议和密钥读取服务商目录，仅读取且不创建记录。新建连接必须带 model_name，连接和首个模型配置一次创建。已有连接可读取目录后添加其他模型。仅支持协议定义的目录接口，其他协议可手动填写模型名。添加模型的 POST 带必需的 Idempotency-Key，重复模型复用原配置。读取只返脱敏标识，连接测试仅使用无私稿样本 |
| GET/POST /skills、/agents、/workflows | 管理个人定义，公共版本复制后独立修改。POST /workflows/{id}/versions 登记只读版本 |
| POST /skills/{id}/submit、POST /workflows/{id}/export、POST /workflows/import | 指定版本和分享清单。导入返回缺失依赖、权限和待绑定项 |
| GET P/statistics、GET /me/usage | 传时间范围、任务或模型筛选。返回正文净增、库存或用量与分币种金额，缺价项独立计数 |
| POST P/exports、GET /files/{id} | format 区分 txt、markdown、backup。下载再次验证归属。仅用于预览的原件与预览同时失效，下载返回 404。已提交的原件和有效素材引用不因预览到期而失效。导出文件按自身期限检查 |
| GET/PATCH /admin/policy、GET /admin/jobs、GET/POST /admin/backups | 管理注册与资源配置、读取脱敏任务状态、生成备份清单。整站恢复走独立运维流程 |

### 2.1 首版交互所需的补充接口

| 方法及路径 | 核心契约 |
| --- | --- |
| GET/PUT B/chapters/{chapterId}/outline、POST B/outline-proposals | 获取和修改章纲，生成待选计划，返回锁定项与差异。批量规划不得启动正文生成 |
| POST B/analysis/preview、GET T/items | 按选章清单返回覆盖范围、可复用项、待分析项及预估用量。分页读取逐章状态、版本和证据统计，任务级原因见 GET T |
| GET/PUT P/memory-policy、POST B/facts/{id}/revoke | 读取与更新作品审核策略，撤回后使依赖失效，保留决策历史 |
| GET/POST P/style-profiles、POST P/style-profiles/{id}/approve | 管理文风样本和偏好版本，确认后才用于指定范围 |
| PUT P/goals、POST C/releases | 记录作者目标和人工发布状态。请求不向发布平台发送内容 |
| POST /workflows/{id}/validate、POST /workflows/{id}/debug | 检查依赖和回路，在隔离副本调试所选节点，实际模型调用仍需授权和统计 |
| GET T/trace、GET /me/notifications | 只读查看执行轨迹与站内通知，重开通知不触发任务 |
| POST /skills/import、POST /skills/{id}/export、POST /admin/submissions/{id}/decisions | 校验技能清单，导出作者选择的文件，对指定公共版本做审核决定 |

### 2.2 已有需求的补充契约建议

| 方法及路径 | 核心契约 |
| --- | --- |
| GET /auth/options、POST /admin/invites、POST /admin/invites/{id}/revoke | 公开返回注册模式、验证要求和可用找回方式。邀请码仅由管理员签发、撤销。注册时校验策略并核销有效邀请码，禁注册仍允许登录 |
| POST /auth/recovery、POST /auth/reset | 使用恢复码时，校验并一次性核销后重置，过期或重复使用只给通用提示。未验证邮箱无找回权限 |
| POST B/chapters、PUT C/draft | 在线和离线建章均携带 client_chapter_id 与幂等键。在线建章结果不明时，当前写作台内关闭再打开弹窗、重试遇到 4xx 后继续核对，沿用原 ID、请求体和键。离线创建成功后返回本机与服务端章 ID 对应关系。同键同内容重放返回原结果。保存时沿用操作标识与 If-Match，目标卷已移除则提示重新选卷 |
| GET/POST B/volumes、PATCH/DELETE B/volumes/{id}、POST B/volumes/{id}/restore、POST B/volumes/{id}/enable、DELETE C、POST C/restore、POST C/enable | 卷章操作核对归属和目录版本，删除前列出子项及引用，恢复时检查原位置 |
| GET/POST C/annotations、PATCH/DELETE C/annotations/{id} | 管理批注与书签。传来源版本、段落与范围，返回原位置、可用新位置及待定位状态。人工改绑时核验目标版本 |
| POST /project-restores/preview、POST /project-restores/{id}/commit | 上传完整作品包，返回 titles、duplicates、files 与 book_counts。摘要统计章节、当前草稿字数（不累加旧修订）、所有正文版本、有效定稿章数、实体、世界、大纲、批注与书签、记忆。个人包预览的 book_counts 为 null。错误格式、版本或校验值、不符合单书范围分别提示 invalid_package、invalid_checksum、not_project_package。确认带 Idempotency-Key，可选 title 仅用于单书，去空白后非空且输入最长 200 字符。确认前重新校验源文件，原子创建独立副本。回执丢失按同一预览、原参数及原键重试，已完成的作业不再创建作品 |

## 3. 单章生成示例

以下 ID 为文档占位值。创建请求 POST B/tasks，另带幂等键。服务端按本次范围复查模型和授权，不信任客户端给出的价格、作者或任务状态。

~~~json
{
  "kind": "generate_chapter",
  "chapter_id": "ch12",
  "base_revision_id": "r7",
  "model_profile_id": "m1",
  "workflow_version_id": "wf3",
  "instruction": "保留开头，从码头追逐处续写",
  "locked_paragraphs": ["p1"],
  "candidate_count": 1,
  "max_revision_rounds": 1,
  "overrides": [{"node": "writer", "model_profile_id": "m2"}]
}
~~~

~~~json
{"task_id":"t9","status":"queued","generation":1,"chapter_id":"ch12","last_seq":1}
~~~

批量分析使用 kind 为 analyze_history，scope 为 all 或 selected，后者提交逐章 ID。服务端冻结原文版本与配置清单，不能复用此任务创建新章。全书审稿使用独立的 review 任务，不顺带批准记忆。

### 3.1 启用单章写作 Agent

以下示例按调用顺序排列。用当前作者的真实 UUID 替换占位符。所有写操作带会话和 CSRF，创建任务与确认操作分别使用独立的 `Idempotency-Key`。本示例使用 OpenAI-compatible Chat Completions，连接地址追加 `/chat/completions`，需支持 `tools` 与 `tool_calls`。工具默认关闭。

**保存角色**　`POST /agents` 返回 200。取响应的 `id` 作为节点的 `agent_version_id`。`GET /agents` 分页读取个人版本。`POST /agents/{version_id}/versions` 使用同样的请求体创建新版本，保留原版本。可选 `project_id` 限定适用作品。角色的 `skill_ids` 绑定技能版本，`model_profile_id` 设置默认模型。

~~~json
{
  "title": "渡口主笔",
  "definition": {
    "prompt": "遵照 {{ plan }} 写本章。写到渡口前，查清雾灯的位置。",
    "context_sources": ["notes"],
    "tools": ["search_notes"]
  }
}
~~~

**绑定流程**　`POST /workflows` 返回 200。以下流程先调用任务模型生成章纲，等作者确认后再调用主笔。另用 `POST /agents` 创建下面的章纲角色，把它的 `id` 填入 `planner-id`。这样，章纲节点只使用过滤后的草稿和指令，指定素材由主笔按需查询。

~~~json
{"title":"章纲","definition":{"prompt":"只提出本章的行动顺序。","context_sources":[]}}
~~~

将两个角色版本绑定到流程。

~~~json
{
  "title": "确认章纲后写一章",
  "definition": {
    "nodes": [
      {"id": "plan", "type": "outline", "agent_version_id": "planner-id"},
      {"id": "gate", "type": "author_confirm", "inputs": {"text": "plan.output"}},
      {"id": "writer", "type": "write_candidate", "agent_version_id": "agent-id", "inputs": {"plan": "gate.approved"}}
    ],
    "edges": [["plan", "gate"], ["gate", "writer"]]
  }
}
~~~

**预览与提交**　先将以下请求发给 `POST B/context/preview`。作者核对后，将返回的 `context_hash` 加入原请求，再发给 `POST B/tasks`。预览不会请求模型。工作流的哈希涵盖资料、基准、计划、参数和授权信息。提交携带的哈希过期时返回 `409 stale_context`。省略哈希时仍按提交时的权限重新解析计划。

~~~json
{
  "kind": "generate_chapter",
  "chapter_id": "chapter-id",
  "base_revision_id": "draft-id",
  "workflow_version_id": "workflow-id",
  "model_profile_id": "profile-id",
  "instruction": "主人公夜渡。先提出章纲，确认后再写候选。",
  "asset_ids": ["granted-asset-id"],
  "allowed_tools": ["search_notes"],
  "max_tool_rounds": 2
}
~~~

- 顶层 `model_name` 表示第一份主笔候选的首选模型。无主笔时显示请求模型。`nodes` 按展开后的执行顺序列出节点 ID、直接依赖、输入映射、角色与技能版本、资料类别、工具、轮次、`models` 及可空的 `fallback`。非工作流任务返回空数组。每项模型含连接 ID、显示名、目标版本、模型配置 ID 和模型名。预览中的 `context` 是本次所选的资料集合，具体节点按角色再过滤。
- 模型优先级依次为本次节点覆盖、节点指定、Agent 默认、任务模型。按候选指定 `candidate_profile_ids` 时，列表长度需与 `candidate_count` 相同，优先于主笔节点配置，同时覆盖该节点会返回 `422 ambiguous_model`。其他节点仍可单独覆盖。嵌套节点用 `子流程ID/节点ID` 指定。
- `context_sources` 可选 `facts`、`states`、`worlds`、`notes`、`references`、`style`。省略时允许任务范围内全部六类，传空数组时不附这些资料。当前章过滤后的草稿、指令和已绑定技能另行传入。限制适用于各个角色。上游自然语言可能引用该角色无权使用的资料时，排队前返回 `422 conflicting_context`。
- 仅单章工作流可启用工具。角色声明和任务授权取交集。任务授权中的每个工具至少有一个角色声明，列表不可重复。空列表配 0 轮，启用时选 1～4 轮。每个节点的每份候选、每次修订单独计轮。每轮允许 1～4 个查询。达到上限后仍可返回最终正文，继续要求查询则停止。轮次只限定执行范围，费用仅统计。

| 工具 | 检索对象 | 返回内容 |
| --- | --- | --- |
| `search_notes` | `notes` 中本书获准且本次选入的素材 | 命中行及位置，或带页段定位的命中片段 |
| `search_facts` | `facts` 中当前可见的已确认事实 | 事实及其可见依据 |
| `search_references` | `references` 中指定章节的可见定稿 | 命中原文及章、版、段定位 |

模型查询参数只有 `{"query":"雾灯"}`。去除首尾空白后为 1～100 个可打印字符，每次最多返回 5 条。工具仅检索已完成权限、视角、截止章、排除和容量筛选的集合。未命中返回空数组。启用工具的角色按需取得相应类别的结构化资料，其他角色仍按各自配置获取资料。工具不可指定其他作品、修改正文或启动后续章节。

**确认章纲**　`GET T` 返回 `status=awaiting_confirmation` 后，从 `waiting` 取待确认的节点 ID，从 `outputs` 读取原章纲。向 `POST T/actions` 提交当前代次和决定，成功返回 200。省略 `approved_text` 则使用原输入。修改时要求节点类型为 `author_confirm`，唯一输入为字符串 `text`，需明确传入 `node_id` 和 1～100,000 个字符的非空白文本。

~~~json
{"action":"confirm","expected_generation":1,"node_id":"gate","approved_text":"雾灯亮起后，主人公才出海。"}
~~~

显式映射 `gate.approved` 可取得确认文本。省略下游映射时，已被作者改写的原输入从默认传递内容移除，原输出仍可回看。确认只继续当前任务，采纳、定稿仍各需作者操作。

### 3.2 智能体目录、样本与角色套件

统一前缀为 `/api/v1`。目录和生命周期使用定义 ID，工作流、演算和追加版本使用版本 ID。以下接口要求登录，POST 沿用 CSRF 校验。

| 操作 | 请求和结果 |
| --- | --- |
| `GET /agents/catalog` | 先限定作者与有效父作品、排除已确认彻底删除的定义，再按 `definition_id` 取最新一版。按更新时间倒序、定义 ID 排序，`cursor` 从 0 起，`limit` 默认 50，范围 1～200。含最新版本、版本数、范围、状态、依赖问题、引用流程版本数和分状态任务数。原 `GET /agents` 继续返回启用且未删除的各版本 |
| `GET /agents/catalog/{definition_id}` | `versions` 降序排列，`unavailable_versions` 列出停用或已删除的版本号。返回 `state`、`issues`、操作基准 `basis`、含节点路径与输入变量名的 `flows` 及任务摘要 `tasks`。任务内容与轨迹仍由原任务接口独立鉴权 |
| `POST /agents`、`POST /agents/{version_id}/versions` | 保留旧请求体，支持可选 `Idempotency-Key`。引用本人可用且范围匹配的技能及已授权模型。追加提交当前最新版 ID，保留作品范围。停用期间可以追加修复版，保存后仍停用。旧基准返回 `409 version_conflict` |
| `POST /agents/catalog/{definition_id}/actions` | 必传 `Idempotency-Key`、`action` 与 `basis`。支持 `copy/disable/enable/archive/restore/delete/purge`。复制指定 `version_id`、`title`，省略 `project_id` 保持原范围，显式 null 表示个人通用。作品专用角色仅可在原书复制。有引用时 `delete` 和 `purge` 均须传 `retain_history=true`。返回目标定义 ID 和状态 |
| `POST /agents/{version_id}/simulate` | 传 `instruction`、`draft`，可选字符串映射 `variables`。单节点演算同时传 `workflow_version_id` 与展开后的 `node_id`。显式映射需填全，保留变量 `draft` 和 `instruction` 不可覆盖。返回提示词、技能文本、模型来源与名称、资料类别和工具声明。只读且不派发 |
| `GET /agents/templates`、`POST /agents/teams` | 模板含四个角色的标识、名称、类型、提示词和资料范围。创建套件必传幂等键和 `title`，可选 `project_id` 及按 `outline/writer/continuity/style` 设置的 `bindings`。各角色可绑定 `model_profile_id` 和 `skill_ids`。原子返回四个角色版本 ID 和 `workflow_version_id` |

`delete` 将全部版本移入回收站，状态为 `deleted`。`restore` 后为 `disabled`。只有回收站的角色可用 `purge`，须传布尔值 `confirm_purge=true`，其他动作省略此字段。未确认或误传字段返回 422。成功返回 `definition_id` 和 `state=purged`。提交后即不可恢复，目录与详情不可见，新键重复请求返回 404。即便后台已清理，原作者仍可用原键和原请求体重放该回执。

同键同请求重放，异请求返回 `409 idempotency_conflict`。缺少必填键返回 `422 missing_idempotency_key`。跨作者、失效父项或不可用绑定返回 404，模型地址未授权返回 403。基准变化、非法状态、未确认引用和启用时最新依赖失效分别返回 409 的 `version_conflict`、`invalid_transition`、`agent_referenced`、`binding_changed`。版本内容、状态和可见引用变化后请刷新。任务状态推进本身不改变操作基准。管理操作不新增任务事件，原任务按既有 SSE 和轨迹接口回看。

单章预览的 `nodes` 增加 `agent_title`、`agent_version`、`skill_labels`、`declared_tools`。实际授权以 `tools` 为准。`model_source` 依次对应 `candidate` 逐稿指定、`override` 本次覆盖、`node` 节点指定、`agent` 角色默认、`task` 任务模型。未调用模型的节点返回 null。

## 4. 事件、冲突与失败

SSE 事件按任务单调编号。事件类型包括 queued、started、node_started、tool_completed、delta、node_completed、awaiting_confirmation、usage、node_failed、paused、failed、uncertain、completed、cancelled、stale。客户端按任务与序号去重，使用 Last-Event-ID 恢复。历史事件已过期时先 GET T 取快照，再从快照序号继续。completed 表示任务完成，生成结果仍为待审。

| 状态 | 示例 code | 交互 |
| --- | --- | --- |
| 401 | session_expired | 锁定身份相关操作，保留未同步修改，原账号重新登录 |
| 403 / 404 | action_forbidden / not_found | 已授权对象缺少操作权用 403。无权得知对象存在时统一 404 |
| 409 | stale_candidate / invalid_transition | 原选区已变化或流程已前进，重取当前结果并对比 |
| 412 | draft_changed | 旧 ETag 写入失败，保留本机副本，拉取远端稿后由作者合并 |
| 422 | invalid_scope / missing_input | 多章正文请求、缺乏必填输入、无上限修订均不能排队 |
| 429 | rate_limited | POST /auth/register 和 /auth/login 按来源与账号各计数，默认注册 5 次/小时、登录 10 次/15 分钟。登录用户名和已绑定邮箱共用账号额度。超限等待窗口结束，返回 retryable=true |
| 429 | author_queue_limit | 作者已有 20 个排队根任务时拒绝新增或重新入队。原任务状态不变，不新增派发项、事件或回执。释放名额后可重试，已有成功回执仍按原键重放 |
| 429 / 503 | busy / unavailable | 只用于技术负载或服务不可用。先查原任务，禁止盲目重发模型调用 |

接口走查重点为同键重放、同章异键重复定稿、跨账号任务订阅、回放无副作用和关闭自动提取后返回空任务 ID。机器可读定义见 [OpenAPI 快照](./api/openapi-v1.json)。

### 4.1 Agent 事件与恢复

`GET T/events` 的 `tool_completed` 在本地查询成功后发送。事件 ID 对应 `seq`，`candidate_index` 从 0 开始，`turn` 和 `round` 从 1 开始，分别为工具轮次和节点生成轮次。该事件不带查询词、结果原文或模型参数。

~~~json
{
  "task_id": "task-id", "generation": 2, "seq": 11,
  "data": {"node_id":"writer", "node_run_id":"run-id", "tool":"search_notes", "turn":1, "matches":1, "candidate_index":0, "round":1}
}
~~~

启用工具时，Worker 在区分正文和工具调用后才发送正文 `delta`。流式参数分片与续租信号不会写成正文。每次实际调用独立计量。失败或结果不明时仍记录已收到的用量，连接测试同样适用。任务仍在同代运行时，成功响应和已收到用量的失败响应产生 `usage` 事件。金额无依据时保留未知。读取详情、轨迹与事件不会重新执行。任务提交得到 202 之后，执行错误通过 `GET T` 的 `status`、`queue_reason` 和事件查看。

| 阶段 | 返回或原因 | 调用方处理 |
| --- | --- | --- |
| 定义、预览、排队 | 422，含 `invalid_input`、`invalid_agent_policy`、`invalid_agent_node`、`ambiguous_subflow_output` | 检查工具、来源、角色绑定和子流程输出。拒绝时不派发 |
| 节点执行 | `failed`，含 `tool_not_allowed`、`invalid_tool_call`、`invalid_tool_history`、`duplicate_tool_id`、`tool_repeated`、`tool_round_limit`、`required_context_too_long` | 本轮整批拒绝或阻止超长请求。恢复时发现当前检查点保存的工具历史损坏或超出轮次授权，会在模型外发前停止。作者按需回退节点或另建任务，明确失败可按允许动作手动重试 |
| 权限、版本变化 | `stale` 或继续执行时返回 409，含 `binding_changed`、`authorization_changed`、`workflow_preview_required` | 重新核对角色、技能、子流程和模型，预览后另行授权。旧版未完成流程缺少依赖或授权快照时停止外发。旧版已完成候选仍按原规则检查基准和授权 |
| 外部结果不明 | `uncertain`，或暂停后恢复返回 `409 uncertain` | 核查原请求。禁止自动重发和切备用。按最新 `allowed_actions` 操作，另建任务需作者重新决定 |

未启用工具的写章请求和未附修改文本的任务操作沿用旧幂等指纹。用相同键更改工具、轮次或确认文本返回 `409 idempotency_conflict`。旧工作流预览哈希需重新获取。

## 5. 账号级拆书接口

沿用 /api/v1、会话、CSRF、幂等键和事件约定。S 代表 /studies/{study_id}，R 代表 S/runs/{run_id}。拆书不依赖作品 ID。

| 方法及路径 | 核心契约 |
| --- | --- |
| POST /studies、GET /studies、GET S、DELETE S | 本人上传 multipart 字段 file。TXT、Markdown 的查询参数 encoding 可为 utf-8（默认）、gb18030、big5 或带 BOM 的 utf-16。DOCX 和文字 PDF 省略编码。返回 study_id、version_id、title、manifest。详情另含 source_available、章节键与校验值。解析不调用模型 |
| GET S/runs | 仅列本人历次运行和来源状态。source_version 为当次目录版本号，selected_count 为选章数。covered_count 按最新冻结报告统计完整覆盖章数，无报告为 null。report_generation 取最新报告代次，report_generations 降序列出可回看代次，partial 标识最新报告是否有缺口 |
| PUT S/manifest、POST S/preview | 修订目录传 chapters，If-Match 使用双引号包围的 version_id。预览由服务端绑定当前版本，提交 scope、chapter_ids、dimensions、可选 template_version_id 和 model_profile_id。返回 preview_id、keys、dims、templates、模型、地址与分片策略。source_characters 为所选原文的 Unicode 码点总数，不估算 Token 或费用 |
| POST S/runs、GET R、GET R/events | 提交已确认的 preview_id，复核资料、连接、授权和模型执行版本。版本失配返回 409 invalid_preview，不创建任务或分析记录。成功返回 202、task_id、run_id。GET R 的 chapters 按原分析版本和章序给出已选章的 chapter_key、ordinal、title，不附全文。状态和事件包含已选、完成、失败与缺口，支持断线续接 |
| POST R/pause、R/resume、R/cancel、R/retry、R/actions | 专用入口传 expected_generation，通用 actions 另传 action。手动重试复用已完成分片，只继续未完成部分。不明调用禁止直接重发，改变范围需新预览 |
| GET R/progress | 当前任务的已完成分片只读分页，limit 为 1～100。返回 generation、items、next_cursor。引用未命中返回 unsupported，位置为空，阶段结果不生成正式证据 ID |
| GET R/report、GET R/evidence/{evidence_id}、POST R/exports | 报告及 Markdown 导出可指定查询参数 generation，默认最新。返回 coverage、completed_parts、partial、gaps、statistics、findings。缺原件可读历史报告，原文对读不可用。无对应报告返回 404，导出需幂等键 |
| POST R/notes | 传 finding_id、title、body 和可选 tags。返回 asset_id，初始无作品授权 |

GET R/report 的每条结论含等长的 evidence_ids 与 evidence_chapters，按当次目录章序及引文位置排列，一一对应证据 ID 和章节键。无可核实证据时两者均为空数组。按 GET R 的 chapters 对照标题和原序号。原件可用时才请求 GET R/evidence/{evidence_id} 核对引文。历史报告只读，不从后续代次补配对。

分片模型输出的「伏笔与回收」条目可附 role（setup、payoff）及 clue（引文中连续的 2～32 个可打印字符）。仅当两项引文在各自分片可唯一定位、短语相同、不同章先埋设后回收且没有其他有效候选时，报告另附一条 kind 为 inference 的结论，依次带两处证据。无额外模型调用。Markdown 导出标注原文观察、推断或依据不足，逐条保留短引和出处。

范围为空、跨版本章节或无维度返回 422。预览失效返回 409，要求重新确认。撤权后不得继续发送或交付结果。

## 6. SD-28～33 接口契约

下表对应[首版增补](./13-功能缺口与首版确认.md)。批量改稿采用预览、幂等提交、版本校验和快照。

| 方法及路径 | 核心契约 |
| --- | --- |
| POST B/chapter-operations/preview、POST B/chapter-operations/{id}/commit | 拆分、合并、跨卷移动、批量排序、分类与改名。预览返回受影响章节及引用，提交前核对原版本和快照 |
| POST P/imports/{job_id}/compare | 返回每个标题的同名章节 ID 列表，仅比较不写正文。提交时 new 新增独立章，skip 跳过，revision 须带 chapter_id 和草稿 etag，只追加草稿，保留原定稿与发布记录。同名时必须明确处理方式 |
| 首次与追加导入的 finalized_count | 默认 0。仅按导入顺序从新增独立章节中取前 N 章定稿。修订和跳过不占名额。超过新增数量返回 422 invalid_finalized_count，整批不写。只修订时必须为 0 或省略 |
| GET B/release-queue、POST C/releases/preview | 返回库存及折算天数、首个应发位置、连续可发章 ID、连续天数和阻塞原因。无有效目标时天数为 null。预览只读。POST C/releases 固定作者核对的版本、渠道与发布时间，不调用外部平台 |
| POST C/handoffs、GET C/handoffs/{id}、POST C/handoffs/{id}/decisions | 支持手填、复用或手动生成。确认时复核定稿版本、证据与权限。下一章待办只进入计划 |
| POST B/questions、GET B/questions/{id} | 作品内问答返回证据、引用版本、可见范围和未知项。结果不直接写入正文和记忆 |
| POST B/replacements/preview、POST B/replacements/{id}/commit | 跨章替换支持范围与逐处选择，提交时复核所有章节版本。失败不留下半套修改 |
| GET/POST /study-dimensions、POST R/style-proposals | 管理分析维度的版本，仅将作者摘编的方法另存为待审偏好。确认适用作品和场景后才能生效，不挂载参考书 |
| GET /me/storage、POST /me/exports、POST /me/deletion/preview、POST /me/deletion/confirm | 查看本人容量、导出范围及删除影响。删除前重新验证身份，导出不含密钥和会话 |
| POST /me/restores/preview、POST /me/restores/{id}/commit | 个人资料包先列出缺失依赖、来源与冲突，再恢复为独立副本。模型重新绑定，私有资料重新授权 |
| GET T、GET R | 补充排队原因、最近进度时间和允许的动作。外部调用状态不明时先核对，禁止自动重发 |
| POST /me/recovery-code/rotate | 注册完成或重新验证后签发新码，仅显示一次，旧码作废。重置成功同时撤销旧会话 |
| POST B/chapter-operations/{id}/undo-preview、POST B/chapter-operations/{id}/undo | 拆合、批改、追加和替换统一返回 operation_id。撤销只处理本次影响范围。基准不符时返回 409 与需比较的章 ID |
| PUT B/release-queue | 传明确顺序、保留空位和队列版本。重排须带 If-Match，冲突重新读取。预览返回前章已发版本末尾和本章定稿，复制内容单列纯正文 |
| POST B/questions/preview、POST B/questions/{id}/notes | 预览绑定提问内容、截止章、角色、章序和来源清单。选用模型时验证归属和授权，preview_id 同时绑定执行配置、连接版本和授权。target 返回 endpoint、model_name 和 settings。本地检索的 target 为 null，无需外发授权。另存笔记需主动选择，不能写入故事事实 |
| GET/POST /study-templates、PATCH /study-templates/{id} | 模板变更生成新版本。旧版本保留供历史报告回看 |
| POST /style-proposals/{id}/decisions | 传偏好版本、适用作品、场景与同意或拒绝。拒绝或审批前不可用于写作，授权只包含摘编方法 |
| GET /me/exports/{id}、GET /me/restores/{id} | 按账号读取处理进度、结果与失效时间，下载前复核权限。恢复冲突按清单逐项处理，幂等提交 |

Web 确认提问携带原 preview_id 和幂等键。服务端在确认和入队时复核，空串或预览不符返回 409 stale_question，未授权返回 403，目标不属于本人返回 404。拒绝时不写任务、问答范围或派发事件。已成功的同键同参重试只读回执。兼容未带预览标识的直接请求，仍校验本次读取到入队之间的版本。定稿后自动提取若在入队前发生模型换版，定稿保留，extraction_task_id 为空，extraction_error 为 target_changed。

批量预览记录目录版本、各目标草稿版本、原选区与锁定状态。确认时按作者与分支重验全部基准，任一变化都中止整批。离线重放先查询本机章 ID 映射，已创建时返回原章。尚未创建且目标失效才要求重新选卷，用新操作键及原本机章 ID 重新提交。

## 7. 无前端阶段的接口开发规则

### 7.1 每个操作的交付内容

同一行列出的多个动作分别编写契约与测试。实现前补齐下表，交付时用真实 HTTP 响应、事件和数据库副作用复核。对照[页面与交互](./06-页面与交互.md)确认必需的数据、允许动作与恢复信息。

| 项目 | 需要明确的内容 |
| --- | --- |
| 身份和范围 | 稳定的操作名、SD 编号、方法、完整路径、权限、对象归属、父级状态、允许的任务范围。注明匿名入口与后台身份 |
| 请求 | 头、路径、查询、正文或文件字段的类型、必填性、可空性、长度或范围、枚举、默认值及互斥关系。写入只接受白名单字段 |
| 成功 | 状态码、返回头、响应结构和脱敏示例。分页指定稳定排序和游标。异步操作说明结果查询、授权、事件与可执行动作 |
| 并发与重放 | 适用的 ETag、操作键、预览标识、代次或业务唯一性。说明首次成功、同键重放、同键不同内容、并发重复及响应丢失时的结果 |
| 拒绝与恢复 | 权限不足、过期版本、缺少必填输入、资源回收、任务中断的错误码，可否重试及如何找回已提交结果 |
| 副作用与验证 | 写入哪些对象、是否投递事件、是否允许外发、模型调用次数、失败回滚范围、验收编号与兼容性差异 |

交接时从实现导出版本化 OpenAPI。逐项对比契约和运行结果，标明废弃项和替代路径。另附会话建立、CSRF 令牌获取与更新、流式事件、重放、文件上传下载和合成数据示例。不得把权限校验或状态转换留给未来的 Web 客户端。

### 7.2 单章生成与任务落库

第 3 节是对外动作，数据库 v1 的单章约束以 `task.kind = 'write'` 为条件。服务按已支持的操作显式映射，禁止原样透传任意字符串。以下为实现约定，数据库结构保持不变。

| API 输入或会话 | 服务端验证与持久化 |
| --- | --- |
| `kind=generate_chapter` | 仅允许本人当前作品分支。固定 `scope=project`、`kind=write`、`study_id=NULL`。未知操作及直接提交内部枚举 `write` 均拒绝 |
| `chapter_id`、`base_revision_id` | 验证唯一目标章、基准属于本章及当前可用性。写入 `chapter_id` 和 `base_revision`。缺失或多章返回 422。请求体中的基准版本过期返回 409，不创建任务。草稿写入的 `If-Match` 失配仍返回 412 |
| 已认证作者的主动提交 | 确认绑定该章、版本和运行范围。服务器在确认成功时记录 `author_confirmed_at`。不接受客户端指定所有人、确认时间、执行状态或已定稿标记 |
| `workflow_version_id`、节点覆盖 | 校验版本和绑定权限，保存 `flow_version_id` 和已授权输入引用。运行时再核对撤权。子流程和重试不能换章 |
| 分析、审稿及拆书 | 走各自允许的操作。拆书使用 `scope=study` 和 `kind=study`，不得绑定作品、写章基准或写章授权。分析结果不能转入自动连章 |

通用幂等记录按本人、操作、请求键唯一。操作应区分请求方法与规范化资源路径，内容指纹包含所有影响结果的输入与基准。任务表的 `(owner_id, idempotency_key)` 在作者内唯一，服务端为任务键加入操作和资源作用域，避免不同作品同名客户端键相互命中。跨作用域不得返回其他任务。

完成身份与当前授权核验后，先判断本次操作是否已提交，再决定是否重新校验写入基准。并发重放由数据库唯一约束及同一事务内的结果记录协调。回放已完成操作不得重建版本、重复计量或二次投递。外发状态不明时先查原记录，不能根据 HTTP 超时推断模型未收到请求。

### 7.3 契约测试示例

下列标识为合成数据代号。每组同时核对 HTTP 状态、返回内容、数据库变化、事件数及模型调用次数。

| 场景 | 操作 | 预期结果 |
| --- | --- | --- |
| 双端保存 | 会话甲乙同属一人，读取同章 E7。甲以 K1 写入，乙以 K2 和 E7 稍后保存 | 甲收到 200、新版本和新 ETag。乙收到 `412 draft_changed`。只追加一个版本，定稿不变 |
| 成功后回执丢失 | 甲使用 K1、原正文与原 E7 重放，再用 K1 提交不同正文 | 相同输入返回原操作结果，后者返回 409。均不追加版本或字数 |
| 任务与授权 | 提交一章，断线后同键重放。再试多章、缺少基准和内部 `write` 值 | 首次 202，重放取得同一任务。一章一份候选的简单流程只发起一次主笔调用。后三次均为 422 且无额外任务 |
| 事件续接 | 收到序号 7 后断开，使用 `Last-Event-ID: 7` 续接。另测事件已清理、换账号和撤权 | 仅补发后续事件。若历史已清理，重取任务快照和 `last_seq`。无权查看者不能取得快照、片段或历史事件。续接零新增调用 |
| 定稿重复提交 | 作者确认同一当前版本两次，另测关闭自动提取 | 只生效一次，自动提取开启时仅一条提取任务，关闭时零条。两种情形均不新建下一章任务 |

SSE 记录任务标识、单调递增序号、代次、事件类型和该类型允许的内容。事件 ID 对应任务内序号。作品任务、拆书运行和个人策划各自验证订阅范围。状态快照和事件须能解释暂停、等待确认、失败、外部结果不明和终止。断开订阅不代表作者取消或批准。
