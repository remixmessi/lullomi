# 第二版 Web 原型与验收对照

[设计图册](./UI原型/第二版/index.html) · [Web 验证记录](./17-Web实现与验证记录.md) · [验收用例](./11-测试与验收.md) · [接口交接](./16-后端接口交接.md)

按原型顺序列出 142 张设计图。点击图名可打开离线原型，组件指向主要实现，用例号跳到本文末尾的测试名称和源文件。同一组件可能承担多张图的不同状态。用例编号只用于本次对照，后续可按名称定位。

| 对照结果 | 图数 | 判定范围 |
| --- | ---: | --- |
| 已测操作 | 141 | 相关浏览器用例直接操作了这一状态，证据仅限末列。邮件、模型等替身见验证记录 |
| 相邻流程 | 0 | 用例触及同一路径，尚未单独断言图中关键状态 |
| 待补专项 | 0 | 已有相关实现，本轮缺少直接的浏览器操作证据 |
| 仍有差距 | 1 | 设计与实现已知有差异，即使部分操作已测也保留差异 |

这些数字用于安排复核，不能据此判定像素一致、真实设备可用或整站验收通过。账号验证和找回使用邮件中的一次性代码。真实发信、实际模型表现、键盘可达性、窄屏逐图对照和 NAS 实机部署仍需独立核验。

## 账号与书架

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [01 登录](./UI原型/第二版/index.html#1) | [Auth](../apps/lullomi-web/src/features/account/Auth.vue) | 已测操作 | [1](#e1)、[63](#e63) | 用户名登录、设备选择与保持登录互斥 |
| [02 注册账号](./UI原型/第二版/index.html#2) | [Auth](../apps/lullomi-web/src/features/account/Auth.vue) | 已测操作 | [63](#e63) | 邮箱注册与验证开关，策略和注册回执用模拟响应 |
| [03 验证邮箱](./UI原型/第二版/index.html#3) | [Auth](../apps/lullomi-web/src/features/account/Auth.vue) | 已测操作 | [61](#e61) | 旧码提示、重发与验证，浏览器用模拟邮件响应，后端用回环邮箱 |
| [04 找回密码](./UI原型/第二版/index.html#4) | [Auth](../apps/lullomi-web/src/features/account/Auth.vue) | 已测操作 | [61](#e61)、[62](#e62) | 已验证邮箱申请重置码，可改用恢复码，浏览器模拟邮件响应 |
| [05 作品书架](./UI原型/第二版/index.html#5) | [Shelf](../apps/lullomi-web/src/features/books/Shelf.vue) | 已测操作 | [58](#e58)、[73](#e73)、[77](#e77) | 书架打开作品、移除最后一本并恢复，宽屏增列及窄屏滚动 |
| [06 空书架](./UI原型/第二版/index.html#6) | [Shelf](../apps/lullomi-web/src/features/books/Shelf.vue) | 已测操作 | [1](#e1)、[57](#e57) | 空书架直接写作和进入灵感策划 |
| [07 作品概览](./UI原型/第二版/index.html#7) | [Story](../apps/lullomi-web/src/features/story/Story.vue) | 已测操作 | [58](#e58) | 从作品概览继续策划，返回原章 |

## 新书与旧稿

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [08 新书 · 自由创作](./UI原型/第二版/index.html#8) | [CreateBook](../apps/lullomi-web/src/features/books/CreateBook.vue) | 已测操作 | [1](#e1)、[58](#e58)、[59](#e59)、[123](#e123) | 无模型建书、封面预览及语言选择，回执丢失后不重复建书或创建第一章；与其他入口共享页头 |
| [09 新书 · 引导策划](./UI原型/第二版/index.html#9) | [CreateBook](../apps/lullomi-web/src/features/books/CreateBook.vue) | 已测操作 | [57](#e57)、[123](#e123) | 五步引导、跳过、锁定、保存退出与继续；与其他入口共享页头 |
| [10 新书 · AI 对话](./UI原型/第二版/index.html#10) | [NewDiscussion](../apps/lullomi-web/src/features/books/NewDiscussion.vue)、[Discussion](../apps/lullomi-web/src/features/books/Discussion.vue) | 已测操作 | [105](#e105)、[106](#e106)、[107](#e107)～[118](#e118)、[119](#e119)～[122](#e122)、[38](#e38)、[123](#e123) | 无书名多轮策划，列表切换、删除、长回复阅读、直接发送、点选、流式回复、停止、压缩、工具和分支，确认后建书。已有书单轮三方案 |
| [11 导入旧稿 · 选择文件](./UI原型/第二版/index.html#11) | [ImportBook](../apps/lullomi-web/src/features/import/ImportBook.vue) | 已测操作 | [13](#e13)、[84](#e84) | 上传合成 TXT，未授权前不调用模型。重选释放旧预览，取消时可回收空书 |
| [12 导入旧稿 · 核对分章](./UI原型/第二版/index.html#12) | [ImportBook](../apps/lullomi-web/src/features/import/ImportBook.vue) | 已测操作 | [13](#e13) | 改分章边界与标题 |
| [13 导入旧稿 · 确认](./UI原型/第二版/index.html#13) | [ImportBook](../apps/lullomi-web/src/features/import/ImportBook.vue) | 已测操作 | [13](#e13)、[82](#e82) | 确认导入后核对末章并手写，回执丢失时先核对结果 |

## 写作台与版本

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [14 写作台 · 辅助](./UI原型/第二版/index.html#14) | [Assistant](../apps/lullomi-web/src/features/ai/Assistant.vue) | 已测操作 | [9](#e9)、[27](#e27)、[81](#e81)、[91](#e91)、[92](#e92)、[93](#e93)、[94](#e94) | 布局切换、行内辅助与手动插入，建章回执丢失后连续异常重试和首次拒绝后修正 |
| [15 写作台 · 专注](./UI原型/第二版/index.html#15) | [Desk](../apps/lullomi-web/src/features/writing/Desk.vue) | 已测操作 | [9](#e9) | 专注布局进入和退出 |
| [16 写作台 · AI 主笔](./UI原型/第二版/index.html#16) | [Assistant](../apps/lullomi-web/src/features/ai/Assistant.vue) | 已测操作 | [16](#e16)、[17](#e17) | 新书和旧稿按章生成，拒绝、采纳后手写 |
| [17 写作台 · 审稿](./UI原型/第二版/index.html#17) | [Assistant](../apps/lullomi-web/src/features/ai/Assistant.vue) | 已测操作 | [16](#e16)、[17](#e17) | 单章审稿与定稿 |
| [18 写作台 · 精修比稿](./UI原型/第二版/index.html#18) | [Compare](../apps/lullomi-web/src/features/ai/Compare.vue) | 已测操作 | [19](#e19) | 两份候选逐段比对与合并 |
| [19 写作台 · 策划](./UI原型/第二版/index.html#19) | [Desk](../apps/lullomi-web/src/features/writing/Desk.vue) | 已测操作 | [9](#e9) | 策划布局保留原稿，提案编辑另见 25 |
| [20 写作台 · 分屏对照](./UI原型/第二版/index.html#20) | [Desk](../apps/lullomi-web/src/features/writing/Desk.vue) | 已测操作 | [9](#e9) | 只读对照、选择另章和左右停靠 |
| [21 写作台 · 选区改写](./UI原型/第二版/index.html#21) | [Assistant](../apps/lullomi-web/src/features/ai/Assistant.vue) | 已测操作 | [19](#e19) | 选区含表情边界，改写后保留区外内容 |
| [22 保存冲突 · 双端合并](./UI原型/第二版/index.html#22) | [Desk](../apps/lullomi-web/src/features/writing/Desk.vue) | 已测操作 | [1](#e1) | 两个标签并发保存，合并并重新加载 |
| [23 断网与未同步保护](./UI原型/第二版/index.html#23) | [OfflineDesk](../apps/lullomi-web/src/features/writing/OfflineDesk.vue) | 已测操作 | [5](#e5)、[6](#e6)、[47](#e47)、[49](#e49)、[79](#e79)、[85](#e85)、[86](#e86)、[87](#e87)、[88](#e88)、[89](#e89)、[90](#e90) | 断线切章保护、离线刷新、多标签同步、七章部分成功、只读保护、失败下载与恢复 |
| [24 版本历史与恢复](./UI原型/第二版/index.html#24) | [Desk](../apps/lullomi-web/src/features/writing/Desk.vue) | 已测操作 | [13](#e13) | 查看历史、另存修订和恢复原稿 |

## 故事资料与审稿

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [25 故事大纲](./UI原型/第二版/index.html#25) | [Records](../apps/lullomi-web/src/features/story/Records.vue) | 已测操作 | [14](#e14)、[30](#e30) | 树形大纲、组合提案、滚动细纲和历史恢复 |
| [26 人物档案](./UI原型/第二版/index.html#26) | [Records](../apps/lullomi-web/src/features/story/Records.vue) | 已测操作 | [14](#e14)、[65](#e65) | 人物建档及别名定位 |
| [27 世界观](./UI原型/第二版/index.html#27) | [Records](../apps/lullomi-web/src/features/story/Records.vue) | 已测操作 | [14](#e14)、[65](#e65) | 世界规则与设定检索 |
| [28 伏笔管理](./UI原型/第二版/index.html#28) | [Records](../apps/lullomi-web/src/features/story/Records.vue) | 已测操作 | [14](#e14) | 伏笔建档与埋设事件，回收状态另验 |
| [29 记忆与来源](./UI原型/第二版/index.html#29) | [Records](../apps/lullomi-web/src/features/story/Records.vue) | 已测操作 | [14](#e14)、[26](#e26) | 定稿来源、记忆策略和人工决定 |
| [30 审稿中心](./UI原型/第二版/index.html#30) | [Batch](../apps/lullomi-web/src/features/story/Batch.vue) | 已测操作 | [22](#e22) | 指定章节和检查项提交审稿 |
| [31 旧稿分析](./UI原型/第二版/index.html#31) | [Batch](../apps/lullomi-web/src/features/story/Batch.vue) | 已测操作 | [21](#e21) | 选章后补全书，换版后重新预览 |
| [32 审稿结果与证据](./UI原型/第二版/index.html#32) | [ReviewItem](../apps/lullomi-web/src/features/ai/ReviewItem.vue) | 已测操作 | [22](#e22) | 证据对读和手动修改 |
| [33 全书搜索](./UI原型/第二版/index.html#33) | [SearchOriginal](../apps/lullomi-web/src/features/library/SearchOriginal.vue) | 已测操作 | [34](#e34)、[64](#e64)、[65](#e65)、[66](#e66) | 中文与表情边界、版本定位、授权资料和单段定稿引用 |

## 资源与 AI 工具

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [34 创作资源](./UI原型/第二版/index.html#34) | [Resources](../apps/lullomi-web/src/features/library/Resources.vue) | 已测操作 | [20](#e20)、[31](#e31)、[76](#e76) | 手记授权、私人资料导入和整理候选，宽屏侧栏及手机导航 |
| [35 模型管理](./UI原型/第二版/index.html#35) | [Models](../apps/lullomi-web/src/features/ai/Models.vue) | 已测操作 | [33](#e33) | 自定义连接、改址和定价 |
| [36 智能体](./UI原型/第二版/index.html#36) | [AgentManager](../apps/lullomi-web/src/features/ai/AgentManager.vue) | 已测操作 | [25](#e25)、[95](#e95)、[96](#e96)、[98](#e98)、[99](#e99)、[100](#e100)、[101](#e101)、[102](#e102)、[103](#e103)、[104](#e104) | 按角色浏览、版本对照、复制、归档、回收、恢复与彻底删除 |
| [37 智能体配置](./UI原型/第二版/index.html#37) | [AgentManager](../apps/lullomi-web/src/features/ai/AgentManager.vue)、[AgentActivity](../apps/lullomi-web/src/features/ai/AgentActivity.vue)、[AgentTemplates](../apps/lullomi-web/src/features/ai/AgentTemplates.vue) | 已测操作 | [25](#e25)、[97](#e97)、[99](#e99)、[100](#e100)、[101](#e101)、[104](#e104) | 角色提示词、工具权限、技能版本、样本演算、套件与引用确认 |
| [38 技能中心](./UI原型/第二版/index.html#38) | [SkillEditor](../apps/lullomi-web/src/features/ai/SkillEditor.vue) | 已测操作 | [10](#e10)、[28](#e28) | 技能导入与样例试跑 |
| [39 站内技能库](./UI原型/第二版/index.html#39) | [Exchange](../apps/lullomi-web/src/features/ai/Exchange.vue) | 已测操作 | [12](#e12) | 审核后站内安装，个人修改独立 |
| [40 文风管理](./UI原型/第二版/index.html#40) | [Styles](../apps/lullomi-web/src/features/ai/Styles.vue) | 已测操作 | [24](#e24) | 文风候选批准、适用作品和撤销 |
| [41 工作流](./UI原型/第二版/index.html#41) | [Models](../apps/lullomi-web/src/features/ai/Models.vue) | 已测操作 | [11](#e11)、[29](#e29) | 工作流导入、预置模板和版本 |
| [42 工作流画布](./UI原型/第二版/index.html#42) | [Canvas](../apps/lullomi-web/src/features/ai/Canvas.vue) | 已测操作 | [25](#e25)、[72](#e72) | 绑定主笔、节点搜索、连线与缩放 |
| [43 节点调试与轨迹回放](./UI原型/第二版/index.html#43) | [NodeDebug](../apps/lullomi-web/src/features/ai/NodeDebug.vue) | 已测操作 | [25](#e25)、[29](#e29)、[39](#e39) | 单独调试主笔，逐节点回看成功输出和失败状态，回看不发起模型请求 |

## 任务、数据与作品维护

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [44 任务中心](./UI原型/第二版/index.html#44) | [TaskCenter](../apps/lullomi-web/src/features/library/TaskCenter.vue) | 已测操作 | [23](#e23) | 从任务详情查看事件数和来源 |
| [45 任务确认 · 章纲](./UI原型/第二版/index.html#45) | [Assistant](../apps/lullomi-web/src/features/ai/Assistant.vue) | 已测操作 | [25](#e25) | 章纲等待确认，修改内容后按原流程版本继续 |
| [46 审核失败与独立重试](./UI原型/第二版/index.html#46) | [RetryReview](../apps/lullomi-web/src/features/ai/RetryReview.vue) | 已测操作 | [39](#e39) | 写作台和任务中心均可取消，确认只补明鉴，保留清辞意见与候选正文 |
| [47 通知](./UI原型/第二版/index.html#47) | [TaskCenter](../apps/lullomi-web/src/features/library/TaskCenter.vue) | 已测操作 | [23](#e23) | 标记已读，刷新后返回原问题 |
| [48 创作数据](./UI原型/第二版/index.html#48) | [Statistics](../apps/lullomi-web/src/features/library/Statistics.vue) | 已测操作 | [54](#e54) | 每日增量、写作目标设置与清除 |
| [49 存稿与发布记录](./UI原型/第二版/index.html#49) | [Releases](../apps/lullomi-web/src/features/story/Releases.vue) | 已测操作 | [68](#e68) | 连续存稿和手动发布记录 |
| [50 导出与备份](./UI原型/第二版/index.html#50) | [Story](../apps/lullomi-web/src/features/story/Story.vue) | 已测操作 | [13](#e13) | TXT、Markdown 和作品包下载 |
| [51 整书备份与恢复](./UI原型/第二版/index.html#51) | [Snapshots](../apps/lullomi-web/src/features/story/Snapshots.vue) | 已测操作 | [15](#e15) | 快照、恢复前差异和回退版本 |
| [52 回收站](./UI原型/第二版/index.html#52) | [Trash](../apps/lullomi-web/src/features/library/Trash.vue) | 已测操作 | [73](#e73)、[74](#e74)、[75](#e75) | 作品、章节和素材恢复，启用中断后继续 |
| [53 作品设置](./UI原型/第二版/index.html#53) | [BookSettings](../apps/lullomi-web/src/features/story/BookSettings.vue) | 已测操作 | [44](#e44)、[46](#e46)、[59](#e59) | 跨端读回资料、语言、目标、状态及封面，主笔与审稿分别预选，关闭账号外发仍可手写 |

## 个人与站点设置

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [54 账号资料](./UI原型/第二版/index.html#54) | [Profile](../apps/lullomi-web/src/features/account/Profile.vue) | 已测操作 | [51](#e51) | 显示名、内置头像、恢复码与改密 |
| [55 写作偏好](./UI原型/第二版/index.html#55) | [Preferences](../apps/lullomi-web/src/features/account/Preferences.vue) | 已测操作 | [52](#e52) | 个人偏好与作品覆盖顺序 |
| [56 AI 自动调用](./UI原型/第二版/index.html#56) | [Automatic](../apps/lullomi-web/src/features/ai/Automatic.vue) | 已测操作 | [27](#e27)、[78](#e78) | 自动调用继承和覆盖，纯手写不触发，布局恢复后可操作弹窗 |
| [57 设备与离线](./UI原型/第二版/index.html#57) | [Space](../apps/lullomi-web/src/features/account/Space.vue) | 已测操作 | [48](#e48)、[49](#e49)、[80](#e80) | 共享设备隔离，个人设备核对本机稿，拒绝旧版本删除 |
| [58 用量与费用](./UI原型/第二版/index.html#58) | [Usage](../apps/lullomi-web/src/features/account/Usage.vue) | 已测操作 | [33](#e33) | 分组、未知价格与分币种导出 |
| [59 站点 · 运行概览](./UI原型/第二版/index.html#59) | [Site](../apps/lullomi-web/src/features/admin/Site.vue) | 已测操作 | [12](#e12) | 管理员可见 API 与数据库就绪状态和运行中任务入口，未核验所有指标数值 |
| [60 站点 · 账号管理](./UI原型/第二版/index.html#60) | [Site](../apps/lullomi-web/src/features/admin/Site.vue) | 已测操作 | [12](#e12) | 搜索账号、停用与重新启用 |
| [61 站点 · 注册与验证](./UI原型/第二版/index.html#61) | [Site](../apps/lullomi-web/src/features/admin/Site.vue) | 已测操作 | [12](#e12)、[61](#e61)、[62](#e62)、[63](#e63) | 读取并按原值保存公开注册和关闭邮箱验证。作者端邀请及邮件回执用模拟响应 |
| [62 站点 · 公共资源审核](./UI原型/第二版/index.html#62) | [Moderation](../apps/lullomi-web/src/features/admin/Moderation.vue) | 已测操作 | [12](#e12) | 审核通过、退回原因和作者回看 |
| [63 站点 · 备份与恢复](./UI原型/第二版/index.html#63) | [Site](../apps/lullomi-web/src/features/admin/Site.vue) | 仍有差距 | [12](#e12) | 保存与读回 UTC 计划，手动备份经后台校验后预览。目录与升级前备份由部署者管理，整站恢复须使用隔离环境 |
| [64 站点 · 运行配置](./UI原型/第二版/index.html#64) | [Site](../apps/lullomi-web/src/features/admin/Site.vue) | 已测操作 | [12](#e12) | 浏览器拦截并发上限 9，改回原值保存。容量与档位组合未逐项操作 |
| [65 站点 · 操作日志](./UI原型/第二版/index.html#65) | [Site](../apps/lullomi-web/src/features/admin/Site.vue) | 已测操作 | [12](#e12) | 停用操作的日志可见，搜索和时间筛选另验 |

## 关键操作与主题对照

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [66 发送前预览](./UI原型/第二版/index.html#66) | [Assistant](../apps/lullomi-web/src/features/ai/Assistant.vue) | 已测操作 | [16](#e16)、[20](#e20)、[34](#e34) | 发送前检查本章资料，预览后撤权不外发 |
| [67 作者终审](./UI原型/第二版/index.html#67) | [Desk](../apps/lullomi-web/src/features/writing/Desk.vue) | 已测操作 | [13](#e13)、[17](#e17) | 作者确认定稿，另存修订不覆盖原稿 |
| [68 记忆审核策略](./UI原型/第二版/index.html#68) | [MemoryPolicy](../apps/lullomi-web/src/features/story/MemoryPolicy.vue) | 已测操作 | [26](#e26) | 切换严谨与平衡策略、明确批量决定 |
| [69 确认整书恢复](./UI原型/第二版/index.html#69) | [Snapshots](../apps/lullomi-web/src/features/story/Snapshots.vue) | 已测操作 | [15](#e15) | 恢复时发现换版需重新预览 |
| [70 调试单个节点](./UI原型/第二版/index.html#70) | [NodeDebug](../apps/lullomi-web/src/features/ai/NodeDebug.vue) | 已测操作 | [29](#e29) | 人工节点模拟、正文节点独立调试 |
| [71 导入工作流](./UI原型/第二版/index.html#71) | [BindWorkflow](../apps/lullomi-web/src/features/ai/BindWorkflow.vue) | 已测操作 | [11](#e11) | 导入后重新绑定智能体 |
| [72 分享技能](./UI原型/第二版/index.html#72) | [Exchange](../apps/lullomi-web/src/features/ai/Exchange.vue) | 已测操作 | [12](#e12) | 提交审核和回看退回原因 |
| [73 整章生成中](./UI原型/第二版/index.html#73) | [Assistant](../apps/lullomi-web/src/features/ai/Assistant.vue) | 已测操作 | [16](#e16)、[17](#e17)、[43](#e43) | 可读流式片段，外发回执不明时禁止恢复和重试，取消后迟到输出不入稿 |
| [74 专注主题 · 暖纸](./UI原型/第二版/index.html#74) | [Desk](../apps/lullomi-web/src/features/writing/Desk.vue) | 已测操作 | [9](#e9)、[52](#e52)、[56](#e56) | 无模型专注写作启用暖纸，保留编辑内容并切换主题 |
| [75 专注主题 · 深色](./UI原型/第二版/index.html#75) | [Desk](../apps/lullomi-web/src/features/writing/Desk.vue) | 已测操作 | [9](#e9)、[52](#e52)、[56](#e56) | 专注写作切换深色，核对原稿和模型入口。未专项测量对比度 |

## 补充页面与交互状态

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [76 重置密码](./UI原型/第二版/index.html#76) | [Auth](../apps/lullomi-web/src/features/account/Auth.vue) | 已测操作 | [61](#e61) | 邮件重置码与二次密码确认，切换方式清空输入 |
| [77 第一章 · 未配置模型](./UI原型/第二版/index.html#77) | [Assistant](../apps/lullomi-web/src/features/ai/Assistant.vue) | 已测操作 | [1](#e1)、[56](#e56) | 无模型可写第一章，能从写作台进入个人模型配置 |
| [78 剧情卡片](./UI原型/第二版/index.html#78) | [Storyboard](../apps/lullomi-web/src/features/story/Storyboard.vue) | 已测操作 | [71](#e71) | 剧情线筛选、卡片关联和解除 |
| [79 旧稿分析 · 全书](./UI原型/第二版/index.html#79) | [Batch](../apps/lullomi-web/src/features/story/Batch.vue) | 已测操作 | [21](#e21) | 复用已分析章节，补齐全书 |
| [80 旧稿分析 · 证据缺口](./UI原型/第二版/index.html#80) | [AnalysisProgress](../apps/lullomi-web/src/features/story/AnalysisProgress.vue) | 已测操作 | [21](#e21)、[42](#e42) | 逐章查看版本和引文缺口，失败后只补未完成章，进入记忆核对来源，换版后旧覆盖失效 |
| [81 临时切换模型](./UI原型/第二版/index.html#81) | [RunOptions](../apps/lullomi-web/src/features/ai/RunOptions.vue) | 已测操作 | [32](#e32) | 临时模型选择与预览确认 |
| [82 选区改写 · 三稿合并](./UI原型/第二版/index.html#82) | [Compare](../apps/lullomi-web/src/features/ai/Compare.vue) | 已测操作 | [19](#e19)、[41](#e41) | 两稿和三稿分段组合，确认前原稿不变，确认后只替换选区 |
| [83 批注与书签](./UI原型/第二版/index.html#83) | [Annotations](../apps/lullomi-web/src/features/writing/Annotations.vue) | 已测操作 | [4](#e4) | 批注和书签按码点定位 |
| [84 本章查找与替换](./UI原型/第二版/index.html#84) | [FindPanel](../apps/lullomi-web/src/features/writing/FindPanel.vue) | 已测操作 | [53](#e53)、[55](#e55) | 查找替换、锁定保护、撤销与跨章入口 |
| [85 导入技能包](./UI原型/第二版/index.html#85) | [PackagePreview](../apps/lullomi-web/src/features/ai/PackagePreview.vue) | 已测操作 | [10](#e10) | ZIP 内容选择、版本与参考资料 |
| [86 模型连接测试](./UI原型/第二版/index.html#86) | [ConnectionDetail](../apps/lullomi-web/src/features/ai/ConnectionDetail.vue) | 已测操作 | [33](#e33) | 测试回环连接并核对计量 |

## 拆书

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [87 拆书 · 上传小说](./UI原型/第二版/index.html#87) | [Study](../apps/lullomi-web/src/features/library/Study.vue) | 已测操作 | [18](#e18) | 上传小说，手动选择分析章节 |
| [88 拆书 · 核对分章](./UI原型/第二版/index.html#88) | [Manifest](../apps/lullomi-web/src/features/library/Manifest.vue) | 已测操作 | [24](#e24) | 拆分章节、改名与新目录保存 |
| [89 拆书 · 分析范围](./UI原型/第二版/index.html#89) | [Study](../apps/lullomi-web/src/features/library/Study.vue) | 已测操作 | [18](#e18)、[36](#e36) | 核对维度、原文字符数与选章范围 |
| [90 拆书 · 分析进度](./UI原型/第二版/index.html#90) | [StudyRun](../apps/lullomi-web/src/features/library/StudyRun.vue) | 已测操作 | [35](#e35) | 已完成片段先读、缺口和手动重试 |
| [91 拆书 · 报告总览](./UI原型/第二版/index.html#91) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [18](#e18)、[36](#e36) | 六维总览、导出、原文对读与回看 |
| [92 拆书 · 世界观](./UI原型/第二版/index.html#92) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [18](#e18)、[40](#e40) | 单章筛选世界观并对读高亮原文，回看不重复调用 |
| [93 拆书 · 文风](./UI原型/第二版/index.html#93) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [36](#e36) | 文风逐条对读、切维度后回到原位置 |
| [94 拆书 · 写作手法](./UI原型/第二版/index.html#94) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [18](#e18)、[40](#e40) | 单章筛选写作手法并核对条目与原文 |
| [95 拆书 · 情节结构](./UI原型/第二版/index.html#95) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [18](#e18)、[40](#e40)、[45](#e45) | 按章查看情节与原文。只选第一、三章时保留中间空白，跳转后原文随之切换 |
| [96 拆书 · 人物关系](./UI原型/第二版/index.html#96) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [36](#e36) | 人物关系依据不足时清除旧原文高亮 |
| [97 拆书 · 伏笔与回收](./UI原型/第二版/index.html#97) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [18](#e18)、[40](#e40)、[45](#e45) | 跨章配对标为推断，切换埋设和回收、对读另一处短引，往返维度保留位置且不重发 |
| [98 拆书 · 摘成笔记](./UI原型/第二版/index.html#98) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [36](#e36) | 标题、方法、想法、标签和未保存离开确认 |
| [99 拆书 · 手动选章](./UI原型/第二版/index.html#99) | [Study](../apps/lullomi-web/src/features/library/Study.vue) | 已测操作 | [18](#e18)、[36](#e36) | 未勾选时禁止预览，仅发送所选章节 |
| [100 拆书 · 选章报告](./UI原型/第二版/index.html#100) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [36](#e36)、[37](#e37) | 选章提示、旧目录和缺失原件的只读报告 |
| [101 拆书 · 部分报告](./UI原型/第二版/index.html#101) | [StudyRun](../apps/lullomi-web/src/features/library/StudyRun.vue) | 已测操作 | [35](#e35) | 重试后旧代次仍保留缺口 |

## 注册与连接

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [102 用用户名注册](./UI原型/第二版/index.html#102) | [Auth](../apps/lullomi-web/src/features/account/Auth.vue) | 已测操作 | [60](#e60) | 用户名注册、密码核对、恢复码保存确认 |
| [103 站点 · 邀请码](./UI原型/第二版/index.html#103) | [Site](../apps/lullomi-web/src/features/admin/Site.vue) | 已测操作 | [12](#e12) | 生成和撤销邀请码 |
| [104 凭邀请码注册](./UI原型/第二版/index.html#104) | [Auth](../apps/lullomi-web/src/features/account/Auth.vue) | 已测操作 | [61](#e61) | 邀请注册表单与回执采用模拟响应，核销由后端测试覆盖 |
| [105 本站已关闭注册](./UI原型/第二版/index.html#105) | [Auth](../apps/lullomi-web/src/features/account/Auth.vue) | 已测操作 | [62](#e62) | 模拟关注册后仍保留登录与找回 |
| [106 保存一次性恢复码](./UI原型/第二版/index.html#106) | [Auth](../apps/lullomi-web/src/features/account/Auth.vue) | 已测操作 | [60](#e60) | 未确认保存时不能继续，复制到系统剪贴板未自动检查 |
| [107 使用恢复码找回](./UI原型/第二版/index.html#107) | [Auth](../apps/lullomi-web/src/features/account/Auth.vue) | 已测操作 | [60](#e60) | 用户名错误可重试，正确恢复后用新密码登录 |
| [108 私有模型 · 地址待核准](./UI原型/第二版/index.html#108) | [ConnectionDetail](../apps/lullomi-web/src/features/ai/ConnectionDetail.vue) | 已测操作 | [33](#e33) | 未核准地址拒绝授权，改回允许的回环地址后再测试 |

## 恢复与稿件保护

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [109 从作品包恢复为新书](./UI原型/第二版/index.html#109) | [BookRestore](../apps/lullomi-web/src/features/account/BookRestore.vue) | 已测操作 | [2](#e2)、[3](#e3) | 作品摘要、原名或改名副本、丢回执重试和打开新书 |
| [110 作品包校验失败](./UI原型/第二版/index.html#110) | [Transfer](../apps/lullomi-web/src/features/account/Transfer.vue) | 已测操作 | [2](#e2) | 格式错误、校验值不符、重选文件与取消 |
| [111 核对本机稿件](./UI原型/第二版/index.html#111) | [Space](../apps/lullomi-web/src/features/account/Space.vue) | 已测操作 | [47](#e47)、[49](#e49)、[50](#e50) | 对照两份稿件、跨设备模式找回本机稿 |
| [112 离线新章 · 重新选卷](./UI原型/第二版/index.html#112) | [OfflineDesk](../apps/lullomi-web/src/features/writing/OfflineDesk.vue) | 已测操作 | [48](#e48) | 原卷被移除时重新选择位置 |
| [113 重新定位批注与书签](./UI原型/第二版/index.html#113) | [Annotations](../apps/lullomi-web/src/features/writing/Annotations.vue) | 已测操作 | [4](#e4) | 定位丢失后重新绑定原批注和书签 |

## 卷章整理与批量修改

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [114 卷章管理](./UI原型/第二版/index.html#114) | [Directory](../apps/lullomi-web/src/features/story/Directory.vue) | 已测操作 | [7](#e7)、[74](#e74) | 批量选择与移除确认 |
| [115 拆分章节](./UI原型/第二版/index.html#115) | [Directory](../apps/lullomi-web/src/features/story/Directory.vue) | 已测操作 | [7](#e7) | 指定拆分位置和新标题，核对目录 |
| [116 合并章节](./UI原型/第二版/index.html#116) | [Directory](../apps/lullomi-web/src/features/story/Directory.vue) | 已测操作 | [7](#e7) | 合并章节并核对正文 |
| [117 批量调整预览](./UI原型/第二版/index.html#117) | [Directory](../apps/lullomi-web/src/features/story/Directory.vue) | 已测操作 | [7](#e7) | 预览调整内容后提交 |
| [118 追加旧稿](./UI原型/第二版/index.html#118) | [ImportBook](../apps/lullomi-web/src/features/import/ImportBook.vue) | 已测操作 | [8](#e8)、[83](#e83) | 重名比较、跳过、修订只存草稿，显式定稿仅计新增章 |
| [119 跨章节查找与替换](./UI原型/第二版/index.html#119) | [Directory](../apps/lullomi-web/src/features/story/Directory.vue) | 已测操作 | [7](#e7)、[55](#e55) | 从本章进入跨章替换和逐处选择 |
| [120 版本变化 · 整批暂停](./UI原型/第二版/index.html#120) | [Directory](../apps/lullomi-web/src/features/story/Directory.vue) | 已测操作 | [7](#e7) | 预览后另一标签改稿，整批停止 |
| [121 批量修改记录与撤销](./UI原型/第二版/index.html#121) | [Directory](../apps/lullomi-web/src/features/story/Directory.vue) | 已测操作 | [7](#e7) | 从操作记录预览并确认撤销 |

## 章节交接

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [122 整理章节交接](./UI原型/第二版/index.html#122) | [Handoff](../apps/lullomi-web/src/features/story/Handoff.vue) | 已测操作 | [67](#e67) | 同版交接复用与手记保留 |
| [123 上章回顾](./UI原型/第二版/index.html#123) | [Handoff](../apps/lullomi-web/src/features/story/Handoff.vue) | 已测操作 | [67](#e67) | 查看上章回顾，沿用作者待办 |
| [124 交接依据已换版](./UI原型/第二版/index.html#124) | [Handoff](../apps/lullomi-web/src/features/story/Handoff.vue) | 已测操作 | [67](#e67) | 换版后排除旧记忆依据 |

## 连载与读者预览

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [125 正文发布队列](./UI原型/第二版/index.html#125) | [Releases](../apps/lullomi-web/src/features/story/Releases.vue) | 已测操作 | [68](#e68) | 队列留空、顺序调整与连续存稿 |
| [126 读者预览 · 章节连读](./UI原型/第二版/index.html#126) | [Releases](../apps/lullomi-web/src/features/story/Releases.vue) | 已测操作 | [68](#e68) | 连读时只复制当前章纯正文 |
| [127 手动登记发布](./UI原型/第二版/index.html#127) | [Releases](../apps/lullomi-web/src/features/story/Releases.vue) | 已测操作 | [68](#e68) | 跳章登记、渠道和发布记录 |

## 全书问答

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [128 问这本书](./UI原型/第二版/index.html#128) | [Questions](../apps/lullomi-web/src/features/story/Questions.vue) | 已测操作 | [23](#e23) | 截止章节、提问范围预览与结果回看 |
| [129 问答 · 暂时无法确认](./UI原型/第二版/index.html#129) | [Questions](../apps/lullomi-web/src/features/story/Questions.vue) | 已测操作 | [23](#e23) | 无依据时显示暂时无法确认 |
| [130 问答 · 原文证据](./UI原型/第二版/index.html#130) | [Questions](../apps/lullomi-web/src/features/story/Questions.vue) | 已测操作 | [23](#e23) | 原文高亮与有证据的手记 |

## 拆书模板与写法复用

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [131 拆书 · 历次报告](./UI原型/第二版/index.html#131) | [StudyHistory](../apps/lullomi-web/src/features/library/StudyHistory.vue) | 已测操作 | [35](#e35)、[36](#e36) | 按范围筛选，重分章后回看旧版与旧代次 |
| [132 拆书 · 自定义分析模板](./UI原型/第二版/index.html#132) | [Templates](../apps/lullomi-web/src/features/library/Templates.vue) | 已测操作 | [24](#e24) | 创建自定义维度与模板 |
| [133 拆书 · 自定义分析确认](./UI原型/第二版/index.html#133) | [Study](../apps/lullomi-web/src/features/library/Study.vue) | 已测操作 | [24](#e24) | 选择模板与范围并预览 |
| [134 拆书 · 章末钩子 · 选章报告](./UI原型/第二版/index.html#134) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [24](#e24) | 按章末钩子问题分析选章 |
| [135 拆书 · 摘编为文风候选](./UI原型/第二版/index.html#135) | [StudyReport](../apps/lullomi-web/src/features/library/StudyReport.vue) | 已测操作 | [24](#e24)、[36](#e36) | 作者手工摘编，文风候选与私有笔记分开保存 |
| [136 审核文风与适用范围](./UI原型/第二版/index.html#136) | [Styles](../apps/lullomi-web/src/features/ai/Styles.vue) | 已测操作 | [24](#e24) | 逐书审核文风适用范围并撤销 |

## 个人数据与任务

| 设计图 | 主要组件 | 对照结果 | 用例 | 实测范围或待核内容 |
| --- | --- | --- | --- | --- |
| [137 个人空间与数据](./UI原型/第二版/index.html#137) | [Space](../apps/lullomi-web/src/features/account/Space.vue) | 已测操作 | [69](#e69) | 个人空间查看用量并进入分包导出 |
| [138 导出个人空间](./UI原型/第二版/index.html#138) | [Transfer](../apps/lullomi-web/src/features/account/Transfer.vue) | 已测操作 | [69](#e69) | 作品单独打包，原件由本人主动勾选 |
| [139 恢复个人资料](./UI原型/第二版/index.html#139) | [Transfer](../apps/lullomi-web/src/features/account/Transfer.vue) | 已测操作 | [37](#e37)、[69](#e69) | 同名保留、缺少原件及带原件恢复 |
| [140 注销影响预览](./UI原型/第二版/index.html#140) | [CloseAccount](../apps/lullomi-web/src/features/account/CloseAccount.vue) | 已测操作 | [70](#e70) | 注销影响预览和取消 |
| [141 注销账号 · 二次验证](./UI原型/第二版/index.html#141) | [CloseAccount](../apps/lullomi-web/src/features/account/CloseAccount.vue) | 已测操作 | [70](#e70) | 确认与错误密码，注销后撤销旧会话和下载 |
| [142 排队原因与任务恢复](./UI原型/第二版/index.html#142) | [TaskCenter](../apps/lullomi-web/src/features/library/TaskCenter.vue) | 已测操作 | [23](#e23)、[39](#e39)、[43](#e43) | 回看任务详情，核对执行位已满、暂停、继续与取消，失败审核单独复核 |

## 浏览器用例索引

[运行步骤与隔离要求](../apps/lullomi-web/README.md) · [后端实测边界](./15-后端实现与验证记录.md)

| 编号 | 测试文件 | 用例名称 |
| --- | --- | --- |
| <a id="e1"></a>1 | [author](../apps/lullomi-web/e2e/author.spec.ts) | 空书架、新书、中文手写、并发冲突与恢复 |
| <a id="e2"></a>2 | [book-restore](../apps/lullomi-web/e2e/book-restore.spec.ts) | 损坏的作品包取消旧预览，可重新选择，确认前不创建副本 |
| <a id="e3"></a>3 | [book-restore](../apps/lullomi-web/e2e/book-restore.spec.ts) | 作品包在空书架同名恢复，改名副本丢回执后可安全重试并打开 |
| <a id="e4"></a>4 | [edit](../apps/lullomi-web/e2e/edit.spec.ts) | 批注书签按码点定位，丢失后从初始版本重新绑定 |
| <a id="e5"></a>5 | [edit](../apps/lullomi-web/e2e/edit.spec.ts) | 共享设备断线阻止切章，重连保存后立即切章不丢稿 |
| <a id="e6"></a>6 | [edit](../apps/lullomi-web/e2e/edit.spec.ts) | 个人设备断线阻止切章，重连保存后立即切章不丢稿 |
| <a id="e7"></a>7 | [edit](../apps/lullomi-web/e2e/edit.spec.ts) | 跨章逐处替换、预览后并发阻断、撤销与拆合 |
| <a id="e8"></a>8 | [edit](../apps/lullomi-web/e2e/edit.spec.ts) | 重名追加先比较，跳过一章，另一章保存为新修订 |
| <a id="e9"></a>9 | [edit](../apps/lullomi-web/e2e/edit.spec.ts) | 写作台六种布局、左右停靠、稿纸保存、组词保护和只读对照 |
| <a id="e10"></a>10 | [exchange](../apps/lullomi-web/e2e/exchange.spec.ts) | 技能 ZIP 仅交换选择的参考资料，追加版本保留旧记录 |
| <a id="e11"></a>11 | [exchange](../apps/lullomi-web/e2e/exchange.spec.ts) | 工作流导出排除个人提示词，导入后重绑智能体 |
| <a id="e12"></a>12 | [exchange](../apps/lullomi-web/e2e/exchange.spec.ts) | 独立站点审核、个人安装、退回原因、邀请撤销和停用测试账号 |
| <a id="e13"></a>13 | [manuscript](../apps/lullomi-web/e2e/manuscript.spec.ts) | 旧稿纠正分章，手写定稿、另存修订、恢复、搜索和三种导出 |
| <a id="e14"></a>14 | [manuscript](../apps/lullomi-web/e2e/manuscript.spec.ts) | 世界规则与人物、树形大纲、伏笔和有定稿来源的手记 |
| <a id="e15"></a>15 | [manuscript](../apps/lullomi-web/e2e/manuscript.spec.ts) | 整书恢复先比较差异，另一标签改稿后须重新预览并保存回退版本 |
| <a id="e16"></a>16 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 新书主笔，拒绝、采纳、手写和审稿定稿 |
| <a id="e17"></a>17 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 旧稿主笔，拒绝、采纳、手写和审稿定稿 |
| <a id="e18"></a>18 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 拆书只发送选章，六类报告、原文对读、摘编、导出与回看 |
| <a id="e19"></a>19 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 选区精修从两份候选各取一段，合并后保留选区外的文本 |
| <a id="e20"></a>20 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 按书授权、场景例外与撤权，预览后更改授权不发送 |
| <a id="e21"></a>21 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 旧稿预览防换版，选一章再补全书，复用和失效 |
| <a id="e22"></a>22 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 批量审稿按选章和检查项执行，查看证据，手动修改 |
| <a id="e23"></a>23 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 问这本书只查截止章内定稿，有证据才能摘记 |
| <a id="e24"></a>24 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 重新分章后选自定义模板，报告摘编文风并按书批准和撤销 |
| <a id="e25"></a>25 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 画布绑定技能与主笔，等待章纲时换模板版本，原任务按作者修改继续 |
| <a id="e26"></a>26 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 平衡模式保留普通记忆，切换严谨后禁批量，作者明确批量采纳 |
| <a id="e27"></a>27 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 自动调用继承与覆盖，行内候选手动插入，组词和纯手写不外发 |
| <a id="e28"></a>28 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 技能样例测试只发送当前技能和样例，正文保持原样 |
| <a id="e29"></a>29 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 单章预设保存后模拟确认、独立调试正文节点并核对修订轮数 |
| <a id="e30"></a>30 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划组合锁定片段，按选章滚动细纲，历史版本对照并恢复 |
| <a id="e31"></a>31 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 私人资料导入不外发，按授权定位、冲突重看、确认标签与剧情候选 |
| <a id="e32"></a>32 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 无主笔片段只供子流程使用，条件演算区分数字与文本，临时模型选择随预览确认 |
| <a id="e33"></a>33 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 更新服务地址需重新授权，选填单价，分组对账与导出 |
| <a id="e34"></a>34 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 搜索原文仅把指定定稿段落带回本章，作者确认前不发起生成 |
| <a id="e35"></a>35 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 逐章先读、失败缺口、手动重试和旧代次互不覆盖 |
| <a id="e36"></a>36 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 拆书研读保留维度位置，旧目录、笔记与文风独立 |
| <a id="e37"></a>37 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 恢复不含原件的拆书仍可查看报告，不能对读和重新发送 |
| <a id="e38"></a>38 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 同一本书的 AI 策划明确授权后直接发送，只引用点选的上轮方案 |
| <a id="e39"></a>39 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 并行审核明确失败后保留正文和另一份意见，作者只重试失败节点 |
| <a id="e40"></a>40 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 拆书六个维度逐项对读，回到报告不再发起模型调用 |
| <a id="e41"></a>41 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 选区三稿逐段组合，合并前后只替换选中内容 |
| <a id="e42"></a>42 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 旧稿分析明确失败后仅补缺口，逐章显示版本和未找到原文的记忆 |
| <a id="e43"></a>43 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 生成中可读片段，排队可暂停恢复，外发未决禁止继续，取消后迟到内容不入稿 |
| <a id="e44"></a>44 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 本书主笔与审稿模型分别预选，临时改选不影响默认，设置不触发外发 |
| <a id="e45"></a>45 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 拆书跨章情节保留未选空白，伏笔配对标为推断，往返两处原文不重发 |
| <a id="e46"></a>46 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 作品隐私可进入账号外发开关，撤回后本书授权保留，仍可手写 |
| <a id="e47"></a>47 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 生产构建断网刷新，旧稿冲突和离线新章独立同步，丢失提交回执不重建 |
| <a id="e48"></a>48 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 离线新章原卷被移除，允许另选位置，退出后锁定旧标签 |
| <a id="e49"></a>49 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 断网组词结束无额外输入事件，过期后共享登录隔离，再用个人设备找回本机稿 |
| <a id="e50"></a>50 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 本机新章首次回执丢失后又编辑，重连须核对两稿且目录只建一次 |
| <a id="e51"></a>51 | [personal](../apps/lullomi-web/e2e/personal.spec.ts) | 修改显示名和内置头像，换发恢复码，改密后重新登录 |
| <a id="e52"></a>52 | [personal](../apps/lullomi-web/e2e/personal.spec.ts) | 写作偏好跨作品生效，已保存布局优先，关闭后恢复个人设置 |
| <a id="e53"></a>53 | [personal](../apps/lullomi-web/e2e/personal.spec.ts) | 本章查找替换保留段落、支持撤销，锁定时不部分改写 |
| <a id="e54"></a>54 | [personal](../apps/lullomi-web/e2e/personal.spec.ts) | 创作数据按期查看每日增量，写作目标可设置并清除 |
| <a id="e55"></a>55 | [personal](../apps/lullomi-web/e2e/personal.spec.ts) | 本章查找直达跨章替换，不把原文放入网址 |
| <a id="e56"></a>56 | [personal](../apps/lullomi-web/e2e/personal.spec.ts) | 无模型第一章可从专注暖纸切换深色，保留原稿并进入个人模型配置 |
| <a id="e57"></a>57 | [planning](../apps/lullomi-web/e2e/planning.spec.ts) | 引导策划跨入口保留，跳步、锁定、保存退出，再从同书直接开写 |
| <a id="e58"></a>58 | [planning](../apps/lullomi-web/e2e/planning.spec.ts) | 新书创建回执丢失后手动重试只建一本、第一章只建一次 |
| <a id="e59"></a>59 | [planning](../apps/lullomi-web/e2e/planning.spec.ts) | 无模型建书预览私人封面，作品设置跨端保存状态、语言、目标和恢复默认封面 |
| <a id="e60"></a>60 | [recovery](../apps/lullomi-web/e2e/recovery.spec.ts) | 无邮箱注册需确认密码与保存恢复码，找回时核对用户名，再登录 |
| <a id="e61"></a>61 | [recovery](../apps/lullomi-web/e2e/recovery.spec.ts) | 邀请注册后按回执验证，重发与邮件重置各自提交，换方式清空输入 |
| <a id="e62"></a>62 | [recovery](../apps/lullomi-web/e2e/recovery.spec.ts) | 关闭注册仍能登录和找回，邮件找回独立于验证开关 |
| <a id="e63"></a>63 | [recovery](../apps/lullomi-web/e2e/recovery.spec.ts) | 邮箱注册按服务端回执继续，切回登录清空密码，共享设备取消保持登录 |
| <a id="e64"></a>64 | [search](../apps/lullomi-web/e2e/search.spec.ts) | 旧稿搜索按段定位，保留中文与表情，已换版时只读查看定稿 |
| <a id="e65"></a>65 | [search](../apps/lullomi-web/e2e/search.spec.ts) | 搜索仅展示已授权素材，切书清空结果，定位人物和设定 |
| <a id="e66"></a>66 | [search](../apps/lullomi-web/e2e/search.spec.ts) | 定位前换版不会误选，搜索词不进入地址 |
| <a id="e67"></a>67 | [serial](../apps/lullomi-web/e2e/serial.spec.ts) | 交接只复用同版记忆，换版仅沿用手记和待办，不调用模型 |
| <a id="e68"></a>68 | [serial](../apps/lullomi-web/e2e/serial.spec.ts) | 发布队列保留空位，跳发不跨缺章，连读复制只取本章，手动登记可回看 |
| <a id="e69"></a>69 | [space](../apps/lullomi-web/e2e/space.spec.ts) | 个人空间按作品分包，另存手记和拆书，主动包含原件才能对读 |
| <a id="e70"></a>70 | [space](../apps/lullomi-web/e2e/space.spec.ts) | 注销预览可取消，密码错误保留账号，明确确认后旧会话和下载失效 |
| <a id="e71"></a>71 | [storyboard](../apps/lullomi-web/e2e/storyboard.spec.ts) | 剧情线按大纲顺序回读，筛选剧情卡并解除误关联，保留锁定细纲 |
| <a id="e72"></a>72 | [storyboard](../apps/lullomi-web/e2e/storyboard.spec.ts) | 工作流画布在手机上搜索节点、连线、缩放与重新布局 |
| <a id="e73"></a>73 | [trash](../apps/lullomi-web/e2e/trash.spec.ts) | 最后一本书移入回收站，启用中断后可重新进入，恢复原书原稿 |
| <a id="e74"></a>74 | [trash](../apps/lullomi-web/e2e/trash.spec.ts) | 卷章管理先确认移除，回收站按目录版本恢复原章 |
| <a id="e75"></a>75 | [trash](../apps/lullomi-web/e2e/trash.spec.ts) | 素材恢复后保留原文，作品须重新授权 |
| <a id="e76"></a>76 | [viewport](../apps/lullomi-web/e2e/viewport.spec.ts) · [导航](../apps/lullomi-web/e2e/navigation.spec.ts) | 创作资源随窗口伸缩，侧栏贴左到底，手机主导航与栏目各占一行。切换布局、拆书详情归属与历史导航另有专项 |
| <a id="e77"></a>77 | [viewport](../apps/lullomi-web/e2e/viewport.spec.ts) | 书架和任务页使用可用宽高，长内容可以滚到末尾 |
| <a id="e78"></a>78 | [viewport](../apps/lullomi-web/e2e/viewport.spec.ts) | 写作台恢复布局后可打开本书自动调用，切换视口保留弹窗 |
| <a id="e79"></a>79 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 两标签从同一份待同步稿连续编辑，刷新后各保留一份 |
| <a id="e80"></a>80 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 设备页的旧移除操作不会删除另一标签刚写入的副本 |
| <a id="e81"></a>81 | [receipts](../apps/lullomi-web/e2e/receipts.spec.ts) | 建章回执丢失后同一弹窗重试只创建一章 |
| <a id="e82"></a>82 | [receipts](../apps/lullomi-web/e2e/receipts.spec.ts) | 导入回执丢失后禁止清理，原请求核对只导入一次 |
| <a id="e83"></a>83 | [receipts](../apps/lullomi-web/e2e/receipts.spec.ts) | 追加导入仅列出将定稿的新章，修订仍为草稿 |
| <a id="e84"></a>84 | [receipts](../apps/lullomi-web/e2e/receipts.spec.ts) | 取消未提交的预览可同时回收空书，重新预览会先释放旧附件 |
| <a id="e85"></a>85 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 另一标签先同步后本章可继续保存，旧标签不能回退缓存 |
| <a id="e86"></a>86 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 离线七章中六章成功后仍能续写刚同步的选中章 |
| <a id="e87"></a>87 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 本机存储失败保留文本、下载入口与离开警告 |
| <a id="e88"></a>88 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 失效的离线新章只读，迟到的输入仍可下载且不能串章 |
| <a id="e89"></a>89 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 同步回执落盘失败时本机稿和原操作一起保留 |
| <a id="e90"></a>90 | [offline](../apps/lullomi-web/e2e/offline.spec.ts) | 旧在线标签重新准备离线不能覆盖新章目录或较新正文 |
| <a id="e91"></a>91 | [receipts](../apps/lullomi-web/e2e/receipts.spec.ts) | 建章丢回执后遇 403 仍复用原请求 |
| <a id="e92"></a>92 | [receipts](../apps/lullomi-web/e2e/receipts.spec.ts) | 建章丢回执后遇 408 仍复用原请求 |
| <a id="e93"></a>93 | [receipts](../apps/lullomi-web/e2e/receipts.spec.ts) | 建章丢回执后遇 429 仍复用原请求 |
| <a id="e94"></a>94 | [receipts](../apps/lullomi-web/e2e/receipts.spec.ts) | 首次建章明确被拒绝后可修正标题再提交 |
| <a id="e95"></a>95 | [agentManagement](../apps/lullomi-web/e2e/agentManagement.spec.ts) | 按定义去重，比较并从旧版继续编辑 |
| <a id="e96"></a>96 | [agentManagement](../apps/lullomi-web/e2e/agentManagement.spec.ts) | 复制、归档、恢复、启用与回收 |
| <a id="e97"></a>97 | [agentManagement](../apps/lullomi-web/e2e/agentManagement.spec.ts) | 模板与单节点演算、搜索、跳转画布、四人套件与删除前确认引用 |
| <a id="e98"></a>98 | [agentManagement](../apps/lullomi-web/e2e/agentManagement.spec.ts) | 窄屏丢失回执后重试，停用时可追加修复版 |
| <a id="e99"></a>99 | [agentManagement](../apps/lullomi-web/e2e/agentManagement.spec.ts) | 空目录选用模板、切换保护、空格切换资料和检索联动、多宽度版本对比 |
| <a id="e100"></a>100 | [agentManagement](../apps/lullomi-web/e2e/agentManagement.spec.ts) | 窄屏套件弹窗、长名称和归档后找回角色 |
| <a id="e101"></a>101 | [agentManagement](../apps/lullomi-web/e2e/agentManagement.spec.ts) | 删除最后一个角色后页内与整页刷新，保护未保存输入，窄屏取消与确认彻底删除 |
| <a id="e102"></a>102 | [agentManagement](../apps/lullomi-web/e2e/agentManagement.spec.ts) | 另一标签页恢复时拒绝旧确认，刷新清除旧选择 |
| <a id="e103"></a>103 | [agentManagement](../apps/lullomi-web/e2e/agentManagement.spec.ts) | 多项回收时只清理所选角色，回执丢失后同键重试 |
| <a id="e104"></a>104 | [agentManagement](../apps/lullomi-web/e2e/agentManagement.spec.ts) | 删除提交成功后目录断网，仍可新建并进入回收站 |
| <a id="e105"></a>105 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 新书策划对话连续追问、锁定、恢复，作者最终确认才建书 |
| <a id="e106"></a>106 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划对话从最近记录继续，建书回执丢失和两个标签确认只建一本 |
| <a id="e107"></a>107 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划 Agent 等待首字可停，流中刷新保留片段，待发追问不会自动发送 |
| <a id="e108"></a>108 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划 Agent 压缩后查询草案，使用量和备选隔离，从历史轮分支 |
| <a id="e109"></a>109 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划 Agent 生成中改问须重新预览，已取消的问题可以回看 |
| <a id="e110"></a>110 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划 Agent 编辑压缩纪要，重新生成保留旧对话，不带入旧答案 |
| <a id="e111"></a>111 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划 Agent 首轮重做和对话内查找，分支彼此独立 |
| <a id="e112"></a>112 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划工作区长回复独立滚动，点选直接续聊，跨会话与窄屏恢复 |
| <a id="e113"></a>113 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划点选回执丢失后主动核对，复用原键且不重复调用 |
| <a id="e114"></a>114 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划点选时撤回授权，不发送输入框内容或改写草案 |
| <a id="e115"></a>115 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 策划方向可组合后直接发送，自行回答仍可预览且不携带未选项 |
| <a id="e116"></a>116 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 流式回复切换对话后可继续阅读，上翻期间结束生成不跳到底部 |
| <a id="e117"></a>117 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 手写策划点击或快捷键直接发送，输入法与重复点击不会误发 |
| <a id="e118"></a>118 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 手写直发在范围校验失败与回执丢失后保留内容，手动重试只调用一次 |
| <a id="e119"></a>119 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 删除对话可取消，删除其他项保留当前输入，窄屏删除当前项后回到空白会话 |
| <a id="e120"></a>120 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 生成中删除会停止任务；删除回执丢失时同键重试，旧链接不再显示内容 |
| <a id="e121"></a>121 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 删除源对话后，仍被分支引用的完成轮次可读并可继续分支 |
| <a id="e122"></a>122 | [model](../apps/lullomi-web/e2e/model.spec.ts) | 删除确认期间会话已在另一标签续聊时拒绝旧版本删除 |
| <a id="e123"></a>123 | [planning](../apps/lullomi-web/e2e/planning.spec.ts) | 自由创作、引导策划和 AI 对话的页头在 1440、390、320 px 下对齐，切换入口保留表单 |
