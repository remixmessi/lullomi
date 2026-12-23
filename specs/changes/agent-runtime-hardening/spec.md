# Agent 工具循环可靠性增强

## 目的与验收条件

参考本机 OpenClaw 的工具重复保护和 PI-Desktop 的权限边界、上下文预算、历史恢复思路，增强 Lullomi 写作 Agent 的受限工具循环。范围限于现有 Django、Worker 和合成测试，不引入命令执行、网络访问、委派子 Agent、自动采纳正文或新的数据库表。

| 编号与范围 | 成功与拒绝条件 |
|---|---|
| AR-01 · SD-24/25，W1/W2/W4 | Worker 恢复工具历史前校验批次、调用 ID、工具名、查询、签名、结果形状及结果与当前授权上下文的一致性。历史损坏、超出本次授权或重复的记录在首次模型请求前以 `invalid_tool_history` 失败，不能外发模型或执行查询。 |
| AR-02 · SD-24/25，W1/W4 | 每次 Agent 外发前沿用序列化请求预算检查。工具结果导致下一轮超限时返回 `required_context_too_long`，不创建新的模型调用、不发送下一轮请求。 |
| AR-03 · SD-05/16/23/25，W2/W4/W5 | 暂停、失败、恢复和回退继续复用已持久化的有效工具历史。恢复时只在当前授权任务的对应检查点复用，回退清理受影响节点的历史，工具事件不重复产生。 |

## 影响与边界

- 需求影响：SD-05、SD-16、SD-23、SD-24、SD-25。
- 批次影响：后端 W1、W2、W4、W5 的 Agent 运行链路复测。
- 代码范围：`apps/lullomi-server/worker/agent.py`、`apps/lullomi-server/worker/engine.py`、相关 Agent 测试、工作流设计和后端验证记录。
- 不改变模型连接协议、任务状态机、数据库结构或既有工具白名单。
- 模型配置继续固定为 OpenAI-compatible Chat Completions。请求使用连接地址下的 `/chat/completions`，保留 `messages`、`tools`、`tool_calls` 和流式响应约定，不引入其他供应商协议。
- 工具仍然只有 `search_notes`、`search_facts`、`search_references`，只读取当前作者已授权且当前视角可见的资料。
- OpenClaw、PI-Desktop 和 `var/native` 只读，不复制其通用代码执行或桌面委派能力。

## 验证计划

先补合成失败用例，再运行 Agent 专项测试、后端完整 pytest、Ruff 和 Django 检查。验证记录写入 `doc/15-后端实现与验证记录.md`，记录实际命令、结果和未验证的真实模型、真实长篇及生产混跑风险。事件仍只使用既有 `tool_completed`，不新增无法实时观察的查询开始事件。

## 风险与恢复

历史任务若包含无法通过新校验的工具记录，会以 `invalid_tool_history` 停止，不自动重发模型请求。作者可回退受影响节点或重新创建任务。代码回退不涉及迁移，需暂停 Worker 派发并按现有未决外部请求核对流程执行。

## 当前结论

已确认决策是 Agent 只能作为作者授权的写作辅助，模型输出进入候选区并由作者决定采纳。请求预算的既有守门和本次历史校验按实际测试结果记录，未完成的数据库集成验证保留为风险。

## 验证记录

2026-12-22 · 合成历史记录，无真实稿件或模型外发。`uv run --locked ruff check .`、`ruff format --check .`（96 个 Python 文件）、目标文件 `compileall` 和临时测试密钥下的 Django 系统检查通过。恢复历史纯函数测试共 6 项通过，覆盖 5 种记录篡改、重复调用 ID、重复查询及轮数超限。数据库集成测试因本机 PostgreSQL 未运行而停在 fixture 初始化阶段，断言未执行。Docker daemon 不可用，也未找到 PostgreSQL 本地服务工具，无法启动隔离数据库。`makemigrations --check --dry-run` 报告无模型变更，同时因数据库连接被拒而未能核对迁移历史。完整 Agent 专项及后端回归未运行。
