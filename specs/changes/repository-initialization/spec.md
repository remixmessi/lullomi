# 初始化 Lullomi Git 仓库

## 目的与范围

按用户指定的 [GitHub 仓库](https://github.com/remixmessi/lullomi) 建立首个 Git 版本。纳入已有后端、Web、部署脚本、锁文件、迁移、接口快照、设计文档和变更记录。排除私有配置、数据、缓存、依赖安装目录和本机运行产物。

本次属于仓库交付。已有 SD 需求、第 0～5 批及工作流能力的验收口径以原记录为准。本次无数据库执行，无需补充 migration 或 SQL。

## 验收条件

- 确认目标为空仓库，并使用 `main` 保存项目首个提交。
- 复核完整暂存清单、公开内容及 `git diff --cached --check`。私有配置、数据及本地构建产物不得进入首个提交。
- 推送后核对远端 `refs/heads/main` 与本地提交一致。

## 验证记录

- `git status --short --branch` 确认初始化前缺少 Git 元数据。`gh repo view` 确认目标为 `remixmessi` 账号下的公开、空仓库。`git ls-remote` 返回空引用列表。
- `git check-ignore` 确认私有配置、数据目录、虚拟环境、依赖和本机构建产物被排除。暂存前复核文件类型、凭据常见格式及本机配置值匹配，配置模板匹配项为公开默认值。首提交移除两份历史记录中的本机数据库名，保留实测结论。
- 后端 `ruff check .` 通过。Web 在 Node 24 下运行 `npm run typecheck`、`npm test` 和临时输出目录的 Vite 生产构建，全部通过，单测 25 项。`sh deploy/test_lullomi.sh` 以合成配置通过 20 项离线测试。
- 清理三处文件末尾的多余空行，复查 `git diff --check`、`git diff --cached --check` 及完整暂存清单。
- 本次验证限于仓库内容、静态检查、Web 构建与单测、部署脚本离线测试。未连接数据库或真实模型，未重跑后端集成测试、浏览器联调和目标设备部署。
- 首次提交建立公开历史。后续内容修订可追加提交，本次无数据回退或部署回退操作。
