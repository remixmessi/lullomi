<div align="center">

<img src="apps/lullomi-web/src/assets/stamp.svg" width="112" height="112" alt="Lullomi 标志">

# Lullomi · 露洛米

**面向中文长篇和连载作者的自托管 AI 小说创作工作台。**

[![GitHub Stars][shield-stars]][repo-stars] [![GitHub Forks][shield-forks]][repo-forks] [![GitHub 开放议题][shield-issues]][repo-issues]

[![Python 3.13][shield-python]](apps/lullomi-server/README.md) [![Vue 3][shield-vue]](apps/lullomi-web/README.md) [![Docker Compose][shield-docker]](deploy/README.md#配置与启动)

[快速开始](#快速开始) · [界面预览](#界面预览) · [开发与部署](#开发与部署) · [项目状态](#项目状态) · [参与贡献](#参与贡献)

</div>

在浏览器里开写新书，也可以导入旧稿接着写。你可以全程手写，或让 AI 为指定章节起草候选。你决定采纳哪些段落，也决定何时定稿。

## 主要功能

- **新书与旧稿**。创建作品，或导入 TXT、Markdown 旧稿并预览分章。不配置模型也能写作、保存、检索、定稿和导出。
- **单章 AI 协作**。配置自己的模型连接，授权 AI 为指定章节起草，可发起审稿、逐段采纳候选，再手写接续。
- **全书记忆与版本**。整理人物、设定和伏笔，回查对应的原文依据，或从历史版本恢复为新草稿。
- **拆书与研读**。对独立导入的书稿选章分析，对照报告和原文，保存研读笔记。
- **备份与迁移**。导出作品包并恢复为独立作品，站点也可配置整站备份。

## 快速开始

原生运行整站需要 **Python 3.13、uv、Node.js 24、npm** 和可连接的 **PostgreSQL**。启动脚本一并运行 Web、API 和后台 Worker，Web 与 API 共用一个端口。

### 获取源码和配置

~~~sh
git clone https://github.com/remixmessi/lullomi.git
cd lullomi
~~~

Windows 初次使用且缺少 `config.conf` 时，在项目根目录运行 `.\lullomi.cmd start`，脚本会生成模板并提示填写。macOS 和 Linux 可执行：

~~~sh
cp -n deploy/config.conf.example config.conf
chmod 600 config.conf
~~~

数据库在服务器上时，无需在本机安装 PostgreSQL。编辑根目录 `config.conf`，在 `[database]` 中填写服务器的 `url`、`username` 和 `password`。`url` 形如 `postgresql://db.example.com:5432/lullomi`。[配置项说明](deploy/README.md#本机配置)

### 准备数据库

当前数据库版本为 **0005**。按建库方式选择一条路径，**不要顺序执行 `sql/` 里的所有文件**。

| 你的数据库 | 需要执行的操作 |
| --- | --- |
| 新用户，使用专用空库 | 推荐直接执行一次[全量 SQL](sql/01-lullomi-schema.sql)，已包含 0005，无需再执行增量 |
| 老用户，已执行上一版 0004 全量 SQL | 只执行[0004 → 0005 增量 SQL](sql/02-upgrade-0004-to-0005.sql)，[升级前先停写并备份](#已有库增量升级) |
| 早期站点，Django 只登记到 0002，随后手动执行过旧版 05、06，结构已到 0004 | 按[旧库核对步骤](#已有库增量升级)确认后也只执行[增量 02](sql/02-upgrade-0004-to-0005.sql)，保留原迁移记录 |
| 手动库已到 0005 | 无需执行 SQL |
| Django 管理的库或默认 Compose 部署 | 继续[使用 Django 迁移](#使用-django-迁移)，不要混用手动 SQL |

新装时在 PostgreSQL 上创建专用空库，将库的所有者设为 `config.conf` 中的 `username`。升级时连接原库。下方命令均从仓库根目录开始，将示例连接参数替换为 `[database]` 中的实际值。密码通过 `.pgpass` 或当前终端的 `PGPASSWORD` 提供。若配置了 `sslmode`，相应修改 `PGSSLMODE`。

~~~sh
export PGHOST=db.example.com PGPORT=5432 PGDATABASE=lullomi PGUSER=lullomi
export PGSSLMODE=prefer
~~~

#### 全新库手动执行 SQL

**原生部署推荐直接执行 [全量建库 SQL](sql/01-lullomi-schema.sql)。** 脚本一次初始化专用空库，对应当前业务迁移 `domains.0005_personal_discussion`，包含业务表、Django 框架表、索引、约束、触发器，以及系统服务身份和默认站点策略。请用数据库所有者连接，目标库须保留默认的 `public` schema。从仓库根目录执行，先核对连接目标。

~~~sh
psql -X -c '\conninfo'
psql -X -v ON_ERROR_STOP=1 -f sql/01-lullomi-schema.sql
~~~

脚本在一个事务中完成初始化。执行失败会回滚，修正原因并确认目标库仍为空后即可重试。已初始化的库会拒绝再次执行。

~~~sh
psql -X -v ON_ERROR_STOP=1 -c "
  SELECT (SELECT count(*) FROM pg_tables WHERE schemaname = 'lullomi') AS business_tables,
         (SELECT count(*) FROM pg_tables WHERE schemaname = 'public') AS framework_tables,
         (SELECT count(*) FROM lullomi.account WHERE username = '_worker') AS worker_accounts,
         (SELECT count(*) FROM lullomi.site_policy) AS site_policies,
         (SELECT count(*) FROM public.django_session) AS sessions,
         (SELECT count(*) FROM lullomi.rate_limit_bucket) AS rate_limit_entries,
         (SELECT count(*) FROM lullomi.agent_definition) AS agent_definitions;
"
~~~

全新库预期有 `101` 张业务表、`6` 张框架表、`1` 个服务账号和 `1` 条站点策略。会话、限流记录和智能体定义均为 `0`。核对后即可启动整站。

使用全量 SQL 建库的站点，Django 迁移记录表保持为空。新装和升级均无需执行 [doc/数据库设计/](doc/数据库设计/) 中的设计或验证 SQL。

#### 已有库增量升级

已执行旧版全量 SQL 的用户，按[数据库变更记录](#数据库变更记录)从当前版本逐步升级。每步核对成功后再执行下一步。**不要重跑全量 SQL**。本次从 0004 升至 0005 只需一个增量文件。

1. 等待任务完成，按[已有站点升级流程](deploy/README.md#用脚本更新已有站点)停止写入，备份数据库和附件并验证可恢复。取得新版代码，暂不启动服务。
2. 核对连接与版本。0004 应有智能体表、任务事件索引和已验证的 `task_check2`。若只有已验证的 `ck_task_scope`，跳过本次增量。若策划发送提示需要升级到 0005，也请先做这一步。

~~~sh
psql -X -c '\conninfo'
psql -X -v ON_ERROR_STOP=1 -c "
  SELECT (SELECT count(*) FROM public.django_migrations) AS migrations,
         ARRAY(SELECT name FROM public.django_migrations WHERE app = 'domains' ORDER BY name) AS domains,
         to_regclass('lullomi.agent_definition') AS agent_table,
         to_regclass('lullomi.ix_task_event_owner_started') AS event_index,
         conname, convalidated
  FROM pg_constraint WHERE conrelid = 'lullomi.task'::regclass
    AND conname IN ('task_check2', 'ck_task_scope');"
~~~

   - **上版全量库**的 `migrations` 为 0。
   - **早期转为手动维护的库**允许保留 `0001_initial` 和 `0002_rate_limit_bucket` 两条业务迁移记录。必须确认随后已经手动完成限流审计和智能体主表拆分（历史脚本 05、06），并继续由人工管理。增量会检查相关索引、触发器和外键，保留原迁移记录。不要重跑历史脚本或直接执行 `migrate`。
   - 其他情况先核对[建库与升级方式](deploy/README.md#用脚本更新已有站点)，勿删除或跳过迁移记录。

3. 确认是 0004 手动库后，使用数据库所有者执行以下命令。升级会锁定任务表并校验已有记录。脚本在单个事务内执行，出错会回滚。遇到错误请保持停写并检查版本和冲突数据。

~~~sh
psql -X -v ON_ERROR_STOP=1 -f sql/02-upgrade-0004-to-0005.sql
psql -X -v ON_ERROR_STOP=1 -c "
  SELECT conname, convalidated FROM pg_constraint
  WHERE conrelid = 'lullomi.task'::regclass AND conname IN ('task_check2', 'ck_task_scope');"
~~~

4. 仅返回 `ck_task_scope | t` 且升级成功后，启动新版 API、Worker 和 Web。手动库无需导出迁移或补记迁移历史。

#### 使用 Django 迁移

**备选方式。** 如果希望由 Django 管理迁移记录，从仓库根目录运行以下命令。`migrate` 会创建表、写入初始数据并登记迁移记录。最后一条命令应显示没有待执行的迁移。默认 Compose 部署由容器入口自动执行迁移。[后端运行说明](apps/lullomi-server/README.md#检查与启动)

~~~sh
(
  set -e
  cd apps/lullomi-server
  LULLOMI_SECRET="$(uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(64))')"
  export LULLOMI_SECRET
  uv run --locked python manage.py migrate --noinput
  uv run --locked python manage.py migrate --plan
)
~~~

已有 Django 库按[部署说明](deploy/README.md#用脚本更新已有站点)先停写、备份并核对迁移计划。

#### 数据库变更记录

| 起止版本 | 变更与影响 | 新装 | 旧版手动库升级 |
| --- | --- | --- | --- |
| 0004 → 0005（建书前策划对话） | [0005_personal_discussion](apps/lullomi-server/domains/migrations/0005_personal_discussion.py) 替换 `lullomi.task` 的归属约束并更新表注释。允许已确认发送的个人策划任务，无新增表、列或初始化数据 | [全量 0005](sql/01-lullomi-schema.sql) | [增量 02](sql/02-upgrade-0004-to-0005.sql)，兼容上版全量库及登记到 0002 后手动升至 0004 的旧库。只执行一次，按[升级步骤](#已有库增量升级)核对 `ck_task_scope` |

回退 0005 前先停写。尚无 `personal` 任务时可按[回退步骤](deploy/README.md#回退数据库版本-0005)恢复旧约束和注释。已有个人任务时保留当前库，用升级前备份和匹配代码在隔离库恢复，核对备份后的新增数据再切换。

### 整站启动

在项目根目录运行以下命令之一。Windows 如果提示找不到 `lullomi.cmd`，请先切换到包含该文件的目录，或用脚本的完整路径调用。

| 系统 | 启动 | 停止 | 重启 | 快进更新并启动 |
| --- | --- | --- | --- | --- |
| Windows（CMD 或 PowerShell） | `.\lullomi.cmd start` | `.\lullomi.cmd stop` | `.\lullomi.cmd restart` | `.\lullomi.cmd update` |
| macOS / Linux | `./lullomi.sh start` | `./lullomi.sh stop` | `./lullomi.sh restart` | `./lullomi.sh update` |

默认访问 [http://127.0.0.1:8000](http://127.0.0.1:8000)。登录后可在书架新建作品或导入旧稿。修改配置后用 `restart` 重启服务。仅在通过 Git 克隆且目标版本无需数据库变更时使用 `update`。[完整启停说明](deploy/README.md#整站启动脚本)

## 界面预览

以下是第二版 UI 设计稿，点击图片查看原图。[全部 142 张设计图与离线原型](doc/UI原型/第二版/README.md)

[![三栏写作台设计稿，左侧为章节目录，中间为正文，右侧为 AI 助手][preview-editor]][preview-editor]

| 作品书架 | 旧稿分章 |
| :---: | :---: |
| [![作品书架设计稿][preview-library]][preview-library] | [![导入旧稿与核对分章设计稿][preview-import]][preview-import] |
| **AI 主笔** | **精修比稿** |
| [![单章 AI 主笔设计稿][preview-ai]][preview-ai] | [![正文与候选对照设计稿][preview-revision]][preview-revision] |
| **全书搜索** | **拆书报告** |
| [![全书搜索与原文定位设计稿][preview-search]][preview-search] | [![拆书报告总览设计稿][preview-study]][preview-study] |

## 开发与部署

| 入口 | 内容 |
| --- | --- |
| [Web 开发](apps/lullomi-web/README.md) | Vue 3、TypeScript、Vite，含本地联调和浏览器测试 |
| [后端开发](apps/lullomi-server/README.md) | Django、Django Ninja、PostgreSQL 与独立 Python Worker，可单独运行 |
| [部署与恢复](deploy/README.md) | 原生启停、Docker Compose、数据库升级和恢复 |
| [OpenAPI](doc/api/openapi-v1.json) · [接口交接](doc/16-后端接口交接.md) | 接口定义、会话示例与任务事件 |
| [完整项目文档](doc/README.md) | 需求、架构、数据库、原型与验收 |

## 项目状态

后端第 0～5 批已完成独立交接，Web 处于联调阶段。桌面客户端尚未开工，真实中文输入法、生产负载和目标 NAS 仍待验证。[分批开发计划](doc/10-分批开发计划.md) · [待验证范围](doc/17-Web实现与验证记录.md#剩余范围与回退)

2026-12-22 的隔离回归通过 321 项后端测试、25 项前端单元测试和 94 项浏览器测试。后续改动的实测范围见分项记录。[后端验证](doc/15-后端实现与验证记录.md) · [Web 验证](doc/17-Web实现与验证记录.md#验证环境和阶段结果)

## 参与贡献

先 Fork 仓库，在功能分支中添加本次 `spec.md` 和相关改动，再从 Fork 向上游提交 PR。[贡献指南](CONTRIBUTING.md) · [开发规范](doc/09-项目目录与开发规范.md) · [仓库协作规则](AGENTS.md)

[shield-stars]: https://img.shields.io/github/stars/remixmessi/lullomi?style=for-the-badge&logo=github&logoColor=white&labelColor=263833&color=2e6251
[shield-forks]: https://img.shields.io/github/forks/remixmessi/lullomi?style=for-the-badge&logo=github&logoColor=white&labelColor=263833&color=4a6257
[shield-issues]: https://img.shields.io/github/issues/remixmessi/lullomi?style=for-the-badge&logo=github&logoColor=white&labelColor=263833&color=875731
[shield-python]: https://img.shields.io/badge/Python-3.13-35668c?style=for-the-badge&logo=python&logoColor=white&labelColor=263833
[shield-vue]: https://img.shields.io/badge/Vue-3-246448?style=for-the-badge&logo=vuedotjs&logoColor=white&labelColor=263833
[shield-docker]: https://img.shields.io/badge/Docker-Compose-316989?style=for-the-badge&logo=docker&logoColor=white&labelColor=263833
[repo-stars]: https://github.com/remixmessi/lullomi
[repo-forks]: https://github.com/remixmessi/lullomi/forks
[repo-issues]: https://github.com/remixmessi/lullomi/issues?q=is%3Aissue%20state%3Aopen

[preview-editor]: doc/UI原型/第二版/设计图/14-写作台%20·%20辅助.png
[preview-library]: doc/UI原型/第二版/设计图/05-作品书架.png
[preview-import]: doc/UI原型/第二版/设计图/12-导入旧稿%20·%20核对分章.png
[preview-ai]: doc/UI原型/第二版/设计图/16-写作台%20·%20AI%20主笔.png
[preview-revision]: doc/UI原型/第二版/设计图/18-写作台%20·%20精修比稿.png
[preview-search]: doc/UI原型/第二版/设计图/33-全书搜索.png
[preview-study]: doc/UI原型/第二版/设计图/91-拆书%20·%20报告总览.png
