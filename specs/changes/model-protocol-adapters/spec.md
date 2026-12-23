# 模型协议适配扩展

## 目的与范围

参考本机 OpenClaw 和 PI-Desktop，补充 Lullomi 模型连接的协议适配能力。保留现有 OpenAI-compatible Chat Completions，按参考项目实际使用的协议增加最小可用的请求、流式响应、工具调用和错误映射。所有协议共用当前作者连接、密钥保护、目标授权、作品外发授权、任务代次、未决外部请求和用量统计规则。

本变更涉及后端模型适配、连接配置契约、模型连接表单、协议相关测试和交付文档。模型配置不执行供应商发现，不自动读取外部配置，不改变 Worker 的作者终审、单章授权和候选区规则。

连接协议覆盖 OpenAI-compatible Chat Completions、OpenAI Responses、Anthropic Messages、Google Generative AI GenerateContent、Google Interactions、Google Vertex AI express mode API-key 接入、OpenCode Go Chat Completions 和 Pi Messages。适配器统一转换请求、流式文本、工具调用、终态和用量。服务地址由作者填写，按协议追加固定路径。Google Vertex API-key 接入使用 `aiplatform.googleapis.com` 的 express mode publisher-model 路径，不代表支持 Vertex ADC 或标准项目/区域认证。OpenCode 会话头使用当前任务 ID，使同一任务内的模型调用保持会话关联，单独连接测试使用一次性 ID。

## 验收条件

- 现有 `openai_compatible` 连接行为和接口兼容性保持不变。
- 每个新增协议有明确的协议标识、地址规则、认证方式、请求体、流式事件、工具调用映射和终止状态。测试覆盖请求路由、文本、工具调用、限流、流中断及非流式响应。
- 普通文本、工具调用、流式中断、供应商错误和结果不明分别有合成测试。
- 模型外发前继续复核当前目标授权和任务上下文，HTTP 重定向不转发密钥，结果不明不自动切换协议或重试。
- Agent 工具循环在新增协议下继续使用现有工具白名单、历史校验、调用预算和 `tool_completed` 事件。Pi Messages 的 Pi 工具调用与终止事件须映射为同一内部结构。
- API 文档、协议错误码、连接示例和验证记录与实际实现一致。

## 参考与边界

- OpenClaw 和 PI-Desktop 只读，用于确认协议字段和事件语义，不复制其桌面权限层、插件系统、命令执行或子 Agent 能力。
- 测试只使用合成账号、合成文本和本地模拟服务，不调用真实模型或提交真实密钥。
- 复用现有 `ModelConnection.protocol` 字段，不增加数据库迁移。`Connection` 输入增加协议字段，缺省为 `openai_compatible`。
- `google_vertex` 仅支持 Google Gemini platform express mode 的 API key。标准 Vertex AI 的项目/区域路由及 ADC、Codex/ChatGPT 账号 OAuth、Azure OpenAI deployment 与 `api-version`、Bedrock AWS SDK credential chain/SigV4 均不在当前 `endpoint`、`model_name`、API key 连接契约中。OpenCode Go 的服务级接入仍按作者提供 endpoint 与 API key，不导入或刷新外部账号凭据。

## 验证记录

2026-12-22。使用合成请求和 `httpx.MockTransport` 验证八种协议的请求路由、认证、请求体、SSE 文本、工具调用、429、流中断、非流式响应和 Pi 异常终态。Google Interactions 额外覆盖 `interaction.created`、`step.start` 文本、`step.delta` 文本和工具参数事件。未调用真实模型。Agent 与连接数据库集成测试须在可用的隔离 PostgreSQL 下验证，目标部署环境未测。
