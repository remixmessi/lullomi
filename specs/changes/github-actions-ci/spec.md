# GitHub Actions 持续集成

## 目的与范围

把项目现有的后端回归和 Web 构建检查接入 GitHub Actions。对应后端第 0 批工程验证与 Web 联调阶段的公共回归入口。沿用各批已有的验收口径和 W1～W5 工作流能力。

新增 `.github/workflows/ci.yml`，在面向 `main` 的 PR、`main` 收到推送和手动触发时运行。后端与 Web 各自安装锁定依赖并独立给出检查结果。后端使用临时 PostgreSQL，测试数据沿用现有合成样本。Web 使用仓库的 OpenAPI 快照生成类型，在独立任务中执行测试与生产构建。

干净检出复现了 `npm ci` 缺少 `package-lock.json` 的错误。全局 Git 忽略规则排除了工程已有的锁文件。本次提交范围包含该文件，并通过仓库 `.gitignore` 的例外规则让后续更新正常显示在 Git 差异中。

后端基线全量回归有两项失败。`DELETE P/imports/{job_id}` 抢先匹配了 `DELETE P/imports/cancel-empty`，Django 将 `cancel-empty` 当作任务 ID，返回 422。关联第 1 批 SD-02、U03 与 A12 的导入流程。将静态路由和任务路由放在 `domains/files.py`，静态路由优先注册并保留原操作 ID。以[接口规范](../../../doc/04-API接口规范.md#2-路径与动作)和现有测试为准，重新导出有序的 OpenAPI 快照及 Web 类型。

本次不涉及数据库执行脚本或正式数据库变更。CI 的数据库操作只应用现有 Django 迁移，限于运行期间创建的测试库。站点配置、部署、发布和生产数据均不在变更范围内。

## 验收条件

- 工作流通过 GitHub Actions 静态校验。PR 任务只拥有读取仓库内容的权限，使用托管运行器及临时服务，无需配置仓库密钥。
- 后端在 Python 3.13 上以 `uv sync --locked` 安装依赖。Ruff、Django 检查、迁移差异、OpenAPI 快照比对和 pytest 都能报告失败。pytest 可在临时 PostgreSQL 中创建测试库并应用迁移。
- `cancel-empty` 匹配独立路由。符合条件的空书取消成功，有内容时返回 409 并保留作品，携带任务 ID 的预览取消继续通过回归。接口路径、参数、响应和操作 ID 与已有契约一致。
- Web 在 Node 24 上以 `npm ci` 安装依赖。API 类型再生差异、Vitest、TypeScript 检查和 Vite 生产构建均能报告失败。
- 本地检查与 GitHub 托管运行分别记录。浏览器 E2E、部署和恢复继续按原验收入口验证。

## 验证记录

2026-12-24 在 macOS ARM64 本地验证。后端用 Python 3.13.7、uv 0.12.1 和独立 PostgreSQL 16.14 实例。测试库以 `lullomi_ci` 命名，使用现有合成账号、稿件和模拟模型。Web 用 Node 24.22.3、npm 11.19.1，在临时副本执行。

- 工作流通过 `actionlint` 1.7.9，`run` 脚本通过 `bash -n`。核对了触发条件、仓库读取权限、检出凭据设置和依赖锁路径。`git diff --check` 及新增文件空白检查通过。
- 后端执行 `uv sync --locked`、`uv run --locked ruff format --check .`、`uv run --locked ruff check .`、`uv run --locked python manage.py check` 和 `uv run --locked python manage.py makemigrations --check --dry-run`，均通过，无迁移差异。使用测试设置执行 `export_contract` 并用 `diff -u` 比对，222 条路径和 273 个操作的快照一致。
- 修复前 `uv run --locked python -m pytest -q` 为 440 项通过、2 项失败。调整路由注册后，`uv run --locked python -m pytest -q tests/test_base.py tests/test_files.py` 共 20 项通过。随后全量 pytest 共 442 项通过，无失败或跳过。定向测试已包含在全量结果中。[后端验证记录](../../../doc/15-后端实现与验证记录.md#2026-12-24-持续集成基线)
- Web 执行 `npm ci`、`npm run api`、`npm test` 和 `npm run build`，干净安装和生成类型比对通过，Vitest 11 个文件共 33 项通过，TypeScript 检查和 Vite 构建通过。结构化比较确认 OpenAPI 定义一致，生成类型仅变动对应路由及操作的排列顺序。[Web 验证记录](../../../doc/17-Web实现与验证记录.md#2026-12-24-持续集成基线)

## 待验与回退

工作流按上述触发条件配置，本次实测在本地进行。GitHub 托管运行器、服务镜像拉取和依赖缓存待首次运行确认。浏览器 E2E、部署与恢复演练未执行。根据仓库所有者本次授权，从同仓功能分支向 `main` 创建 PR，并核对 `Backend` 和 `Web` 的实际状态。

如需回退 CI，可还原工作流及贡献指南中的 CI 段落。Web 锁文件是 `npm ci` 和容器构建的输入，可独立保留。回退路由调整时须同步回退 OpenAPI 快照和生成类型，回退后会重新出现上述两项失败。无需数据库回退或新增 SQL。
