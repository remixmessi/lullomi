# 明确 commit、PR 和 Agent 贡献要求

## 目的与范围

在[贡献指南](../../../CONTRIBUTING.md)中明确提交和评审规则及 AI Agent 的额外责任，在[仓库协作规则](../../../AGENTS.md#5-完成一次变更)中同步关键约束。保留先 Fork、随变更提交 `spec.md` 和操作授权要求。不改变产品需求、批次、工作流能力或验收结论。无数据库变更，无需执行 SQL。

## 验收条件

- 一个 commit 只做一件事，允许一并提交必要的测试、迁移和文档。一个 PR 只解决一个问题，尽量 1 个 commit，最多 3 个；说明超限处理、拆分和 `rebase` 原则。
- PR 描述覆盖问题、实现、测试命令与结果、风险或未验证内容、相关 Issue，并列出合并前检查项。
- Agent 只做最小修改，保护已有改动和原作者信息，如实记录验证，排除临时产物，按要求拆分提交和 PR。
- `AGENTS.md` 与贡献指南的提交上限、拆分和署名要求一致，能直接跳转到 PR 和 Agent 贡献要求。

## 验证记录

2026-12-26 首轮在仓库根目录执行 `git diff -- CONTRIBUTING.md`、`git status --short --branch --untracked-files=all` 和 `git diff --check`，仅涉及指南和本说明，未发现空白错误。用 PowerShell 核对两份文档的 19 处链接（含 11 处锚点）、5 项 PR 描述和 4 项合并检查，均通过。两段 Shell 示例通过 `bash --noprofile --norc -n` 语法检查，未执行示例命令。

同日同步第 5 节后，`git diff -- AGENTS.md` 确认仅新增两段规则。PowerShell 复核三份文档的 50 处链接（含 19 处锚点），均有效。`git diff --check` 通过，`git status --short --untracked-files=all` 仅列出两份规范和本说明。

仅改协作文本，未运行构建、业务测试或远端 CI。评审时需人工核对提交数量，未新增 CI 拦截规则。回退时仅撤销两份规范的本次改动及本说明。
