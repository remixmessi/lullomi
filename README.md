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
cp -n deploy/config.conf.example config.conf
chmod 600 config.conf
~~~

编辑根目录 `config.conf`，在 `[database]` 中填写 `url`、`username` 和 `password`。`url` 形如 `postgresql://db.example.com:5432/lullomi`。[配置项说明](deploy/README.md#本机配置)

### 准备数据库

在 PostgreSQL 上创建专用空库，将库的所有者设为 `config.conf` 中的 `username`。从仓库根目录开始，将示例连接参数替换为 `[database]` 中的实际值。密码通过 `.pgpass` 或当前终端的 `PGPASSWORD` 提供。若配置了 `sslmode`，相应修改 `PGSSLMODE`。每个库选择下方一种初始化方式。

~~~sh
export PGHOST=db.example.com PGPORT=5432 PGDATABASE=lullomi PGUSER=lullomi
export PGSSLMODE=prefer
~~~

#### 使用 Django 迁移

从仓库根目录运行以下命令。示例为本次管理命令临时生成 `LULLOMI_SECRET`。`migrate` 会创建框架表、业务表和初始数据，并登记迁移记录。最后一条命令应显示没有待执行的迁移。[后端运行说明](apps/lullomi-server/README.md#检查与启动)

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

#### 全新库手动执行 SQL

以下命令适用于当前版本的原生部署，对应业务结构 `domains.0003_review_controls`。在仓库根目录用 `psql` 确认连接目标，再按编号逐条执行。每步成功后才继续下一步。

~~~sh
psql -X -c '\conninfo'
~~~

##### 1. 执行建表 SQL

先创建 `lullomi` schema、业务表、索引和触发器。[schema_v1.sql](apps/lullomi-server/domains/migrations/schema_v1.sql)

~~~sh
psql -X -v ON_ERROR_STOP=1 --single-transaction \
  -f apps/lullomi-server/domains/migrations/schema_v1.sql
~~~

##### 2. 初始化服务账号、站点策略和登录会话表

~~~sh
psql -X -v ON_ERROR_STOP=1 --single-transaction -f - <<'SQL'
SET LOCAL lullomi.actor_id = '00000000-0000-4000-8000-000000000001';
INSERT INTO lullomi.account (id, username, display_name, account_kind)
VALUES ('00000000-0000-4000-8000-000000000001', '_worker', '系统', 'service');
INSERT INTO lullomi.site_policy
    (site_name, registration_mode, resource_profile, upload_bytes, storage_bytes, worker_limit, retention)
VALUES ('Lullomi', 'open', 'B', 33554432, 1073741824, 2, '{"daily":14,"weekly":8,"monthly":6}');

CREATE TABLE public.django_session (
    session_key varchar(40) PRIMARY KEY,
    session_data text NOT NULL,
    expire_date timestamptz NOT NULL
);
CREATE INDEX django_session_expire_date_idx ON public.django_session (expire_date);
SQL
~~~

##### 3. 执行认证限流 SQL

创建注册和登录使用的限流表及索引。[04-认证限流桶-执行.sql](doc/数据库设计/04-认证限流桶-执行.sql)

~~~sh
psql -X -v ON_ERROR_STOP=1 -f 'doc/数据库设计/04-认证限流桶-执行.sql'
~~~

##### 4. 补齐限流审计和任务轮转索引

[05-限流审计与任务轮转-执行.sql](doc/数据库设计/05-限流审计与任务轮转-执行.sql) 要求已有第 3 步的三列限流表。已执行 04 的手动库只需执行一次 05。若已经完成，跳过本步。

~~~sh
psql -X -v ON_ERROR_STOP=1 -f 'doc/数据库设计/05-限流审计与任务轮转-执行.sql'
~~~

##### 5. 核对初始化结果

全新库预期服务账号和站点策略各 `1` 条，登录会话和限流记录各 `0` 条。升级已有库时应保留原有会话和计数。

~~~sh
psql -X -v ON_ERROR_STOP=1 -c "
  SELECT (SELECT count(*) FROM lullomi.account WHERE username = '_worker') AS worker_accounts,
         (SELECT count(*) FROM lullomi.site_policy) AS site_policies,
         (SELECT count(*) FROM public.django_session) AS sessions,
         (SELECT count(*) FROM lullomi.rate_limit_bucket) AS rate_limit_entries;
"
~~~

前四步各自提交事务。某步报错时，确认该步未提交并修复错误后，从该步继续。核对通过后再启动整站。手动初始化的库后续按版本说明应用 SQL，不登记 Django 迁移历史。

`01-建表设计.sql` 用于独立设计库的约束对照。[数据库设计与验证](doc/03-数据库详细设计.md#8-设计验证与后续迁移)

**已有站点升级。** 先停机、备份并校验，再按当前数据库的管理方式应用目标版本的变更。[已有站点升级流程](deploy/README.md#用脚本更新已有站点)

### 整站启动

~~~sh
./lullomi.sh start
~~~

默认访问 [http://127.0.0.1:8000](http://127.0.0.1:8000)。登录后可在书架新建作品或导入旧稿。用 `./lullomi.sh stop` 停止服务，修改配置或源码后用 `./lullomi.sh restart`。通过 Git 克隆且目标版本无需数据库变更时，可用 `./lullomi.sh update` 快进拉取并启动。[完整启停说明](deploy/README.md#整站启动脚本)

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
