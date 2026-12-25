# Lullomi 后端

Django 与 Django Ninja 提供同源会话 API，独立 Worker 消费 PostgreSQL 中的事务队列。此目录可以单独安装，无 Web 构建步骤。参见[交付记录](../../doc/15-后端实现与验证记录.md)、[接口快照](../../doc/api/openapi-v1.json)与[部署和恢复](../../deploy/README.md)。

## 在本地运行

使用 Python 3.13、uv、独立的空 PostgreSQL 数据库。下列命令从本目录执行，数据库连接由当前 shell 的 `PGHOST`、`PGPORT`、`PGUSER`、`PGDATABASE`、`PGPASSWORD` 决定。请显式设置，确保 Django 和 PostgreSQL 命令行工具指向同一测试实例。Django 默认 localhost、5432、用户和库名 lullomi，不自动读取 `.env`。生产环境从受保护的私有配置加载变量。

### 首次配置

仅在全新本地环境中生成密钥。后续启动和另一终端须安全复用原配置，重新生成会影响会话和已存模型凭据。`LULLOMI_SECURE=0` 仅供本机 HTTP。只做测试时在专用环境完成配置后直接到[服务验证](#服务验证)。

~~~sh
uv sync --locked &&
LULLOMI_SECRET="$(uv run --locked python -c 'import secrets; print(secrets.token_urlsafe(64))')" &&
LULLOMI_MODEL_KEY="$(uv run --locked python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" &&
export LULLOMI_SECRET LULLOMI_MODEL_KEY &&
export LULLOMI_FILES="$PWD/var/files" &&
export LULLOMI_BACKUPS="$PWD/var/backups" &&
export LULLOMI_SECURE=0
~~~

### 检查与启动

确认配置成功后，先核对目标库和迁移计划。

~~~sh
uv run --locked python manage.py check &&
uv run --locked python manage.py migrate --plan
~~~

计划符合预期后，在该本地库执行迁移并启动 API。已有数据的环境先按[升级与回退说明](../../deploy/README.md#备份升级和回退)准备可恢复副本。

~~~sh
uv run --locked python manage.py migrate --noinput &&
uv run --locked python -m uvicorn config.asgi:application --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
~~~

另一个终端在相同配置下执行 `uv run --locked python manage.py worker`，加 `--once` 可单次领取任务。命令行以 Ctrl+C 停止。启用备份需在 PATH 提供兼容服务端的 pg_dump 和 pg_restore。

| 配置 | 作用 |
| --- | --- |
| LULLOMI_SECRET | Django 签名，最短 40 字符。API 与 Worker 共用 |
| WEB_CONCURRENCY | Uvicorn HTTP 进程数，默认 1。实测对照可用 4，需核对内存和数据库连接余量 |
| LULLOMI_MODEL_KEY | 单独的 Fernet 主密钥，保存和使用模型凭据时需要 |
| LULLOMI_FILES / LULLOMI_BACKUPS | 私有附件目录与受限备份目录。必须相互独立。未设备份目录时禁用站点备份 |
| LULLOMI_HOSTS / LULLOMI_SECURE / LULLOMI_TRUST_PROXY | 逗号分隔的主机名、安全 Cookie、受信代理 HTTPS 标头。代理选项默认关闭 |
| LULLOMI_REGISTER_LIMIT / LULLOMI_LOGIN_LIMIT | API 正整数。每个来源和账号分别计数，默认注册 5 次/小时、登录 10 次/15 分钟。所有 API 进程使用同一设置 |
| LULLOMI_REAL_IP_PROXIES | 可选，逗号分隔的直连代理 IP。仅这些代理可以用单个 `X-Real-IP` 提供来源地址，默认只看直连地址 |
| LULLOMI_PRIVATE_ENDPOINTS | 部署者批准的完整内网模型地址列表，逗号分隔，不含尾斜杠。默认不开放内网地址 |
| EMAIL_HOST / EMAIL_PORT / EMAIL_HOST_USER / EMAIL_HOST_PASSWORD / DEFAULT_FROM_EMAIL | 可选 SMTP，STARTTLS，默认端口 587。站点邮箱验证与邮件找回独立配置 |

空库初始迁移创建 99 张业务表、不可登录的服务账号和站点策略。0002 增加认证限流表，0003 补齐审计和任务轮转索引，共 100 张表。0004 增加智能体主表，0005 为建书前个人策划更新任务归属约束，仍为 101 张表。新书每轮经 `/me/book-discussions` 提交给独立 Worker，末轮确认才建书。已有站点先查[升级说明](../../deploy/README.md#用脚本更新已有站点)，核对曾手动执行的变更，避免重复应用相同 DDL。默认公开注册，邮箱验证关闭。建好作者后，以其本人 `GET /api/v1/me` 返回的 UUID 执行 `uv run --locked python manage.py grant_admin UUID`。管理员不自动获得稿件读取权。禁止在该库重复执行设计建表 SQL。

API 的 `X-Frame-Options` 为 `DENY`。关闭 Uvicorn 原始访问日志，使用 `lullomi.http` 记录请求 ID、方法、操作名、HTTP 状态、响应生成耗时与错误类别。用 `X-Request-ID` 关联脱敏的 Django 请求和数据库错误。SSE 耗时截至响应建立。日志不记录请求路径、查询参数、SQL、异常正文或认证信息。

站点管理员从 `GET /api/v1/admin/policy` 读取可见资源建议，切换 `resource_profile` 后可单独调整 `worker_limit`。常驻 Worker 最多并行执行 8 个根任务，跨进程共用全站限额，另有维护线程。每位作者最多排队 20 个、同时运行 2 个根任务，跨作品和拆书合计。恢复与重试受同一排队上限约束。显式提交或重新排队超限时返回 `429 author_queue_limit`，已成功请求的原键仍可重放。队列满时仍可定稿，提取任务标为失败并通知作者。名额释放后可从任务详情单独重试。常驻 Worker 本地 8 个槽位占满时仍刷新队首原因。`SIGTERM` 或 `SIGINT` 会停止领取并等待在途任务。`--once` 同步尝试一次，无常驻维护。超时强制退出后先核对外部请求状态，避免重复调用。

## 服务验证

从 `apps/lullomi-server/` 执行，按[改动类型](../../doc/09-项目目录与开发规范.md#5-每次变更与验证)选择检查。纯文档修改跳过本节。先核对 `PGHOST`、`PGPORT`、`PGUSER` 和 `PGDATABASE` 指向专用测试服务器，使用独立账号、目录和测试密钥，不沿用生产配置。

- 管理命令默认用 [config.settings](config/settings.py)，需要设置 `LULLOMI_SECRET`。先按[首次配置](#首次配置)准备测试变量，无需启动常驻 API 和 Worker。
- [pytest 配置](pyproject.toml)指定 [config.test_settings](config/test_settings.py)，使用临时附件目录、内存邮箱和合成模型响应。数据库连接仍继承 `PG*`，pytest-django 默认创建 `test_` 前缀的独立库，测试账号需有建库权限。不要用环境变量覆盖测试设置。

### 常规回归

~~~sh
uv sync --locked &&
uv run --locked ruff format --check . &&
uv run --locked ruff check . &&
uv run --locked python manage.py check &&
uv run --locked python manage.py makemigrations --check --dry-run &&
uv run --locked python manage.py migrate --plan &&
uv run --locked python -m pytest -q
~~~

迁移计划只列出待执行项，空库安装和旧版升级分别验证。单独复测合成旧稿可用 `uv run --locked python -m pytest tests/test_load.py -q -s`。跨进程和恢复脚本在 pytest 之外运行，分别记录结果。

2026-12-22 [审核整改](../../specs/changes/review-reliability/spec.md)第二轮回归通过 321 项。在隔离环境运行 `uv run --locked python -m pytest -q tests/test_review_consistency.py tests/test_context.py tests/test_contract.py tests/test_import_cancel.py tests/test_files.py tests/test_maintenance.py tests/test_ops.py` 可复测同版重新定稿、旧代次写回、统计、批量审核、导入、附件和备份清理。

运行 `uv run --locked python -m pytest -q tests/test_book_settings.py tests/test_memory.py tests/test_maintenance.py` 可复测私有封面、手动主笔与审稿绑定、逐章分析依据、每日计划与恢复点校验。封面解码使用锁定的 Pillow。站点备份时刻按 UTC 保存，实际路径由部署端指定。使用 `uv run --locked python -m pytest -q tests/test_planning.py tests/test_analysis.py tests/test_mail.py tests/test_manuscript.py tests/test_ops.py` 可复测引导提案与三方案对话、拆书版本、回环邮件、恢复码及作品包改名。可用 `uv run --locked python -m pytest -q tests/test_search.py tests/test_trash.py tests/test_transactions.py tests/test_ops.py` 单独复测分段检索、授权、回收站、并发和统计。交接阶段另跑跨进程、隔离恢复和独立后端 Docker 演练。本轮 ARM64 整站镜像已完成构建及内置库隔离恢复。可选同源托管见 [Web 运行说明](../lullomi-web/README.md)。单独复测自动辅助、写作预设、候选拼接和拆书，可用 `uv run --locked python -m pytest -q tests/test_assistance.py tests/test_presets.py tests/test_candidate_merge.py tests/test_analysis.py`。

### 接口快照

[导出命令](domains/management/commands/export_contract.py)会覆盖目标文件。先导出到本次临时文件，再与[仓库快照](../../doc/api/openapi-v1.json)比较。

~~~sh
mkdir -p var &&
contract_file=$(mktemp "$PWD/var/openapi-v1.XXXXXX") &&
uv run --locked python manage.py export_contract "$contract_file" &&
diff -u ../../doc/api/openapi-v1.json "$contract_file"
~~~

导出成功后，`diff` 返回 0 表示一致，1 表示存在差异，大于 1 表示比较失败。逐项核对操作名、参数、响应、错误与事件，对照[契约测试](tests/test_base.py)及实际请求。仅在变化符合预期且已核实没有他人未合并的快照改动时，用本次导出更新快照并同步[接口说明](../../doc/04-API接口规范.md)。复核后清理本次临时文件。

### 跨进程与恢复

[跨进程脚本](tests/process_smoke.py)创建合成账号和稿件，在回环地址启动临时 ASGI 和模拟模型服务，调用独立 Worker，退出时停进程。使用全新的 `smoke_` 库和附件目录。下例在子 shell 内运行，建库或迁移失败即停止。若示例库名已被占用，换用新的测试库名，不复用或删除原库。

~~~sh
(
  set -e
  export PGDATABASE=smoke_lullomi
  createdb "$PGDATABASE"
  mkdir -p var
  LULLOMI_FILES=$(mktemp -d "$PWD/var/smoke-files.XXXXXX")
  export LULLOMI_FILES
  unset LULLOMI_BACKUPS
  printf '本轮测试库 %s，附件目录 %s\n' "$PGDATABASE" "$LULLOMI_FILES"
  uv run --locked python manage.py migrate --noinput
  uv run --locked python tests/process_smoke.py
  psql -X -v ON_ERROR_STOP=1 -f ../../doc/数据库设计/03-约束验证.sql
)
~~~

核对并发保存、四条写作路径、确认与 SSE 重连的断言。v1 设计库约束检查应返回 `checked_tables=99`，应用 0003 的库应返回 `100`，0004 和 0005 均应返回 `101`。约束脚本只回滚自己的验证数据，测试库和附件目录仍保留，按本次实际名称核对后清理。不要在迁移库执行设计建表 SQL。

另在同一专用测试服务器执行 `PGDATABASE=smoke_lullomi uv run --locked python -m tests.recovery_smoke`。需要 createdb、dropdb、pg_dump 和 pg_restore。[恢复脚本](tests/recovery_smoke.py)另建并回收两个随机库，验证每日备份、损坏和覆盖拒绝、恢复后登录保存与队列状态。整站容器恢复另按[部署说明](../../deploy/README.md)实测。

### HTTP 并发基线

在专用测试服务器上按下例创建新库。每次换新名称和附件目录。[并发脚本](tests/concurrent_smoke.py)在回环地址运行 ASGI、常驻 Worker 和固定 2 秒延迟的模拟服务，仅在该脚本内将两个认证阈值调为 31，建立合成管理员与 30 位作者，按 3、15、30 人分组，同时执行 1、3、8 个后台任务。每组每人提交 20 次万字稿。对照多进程时将 `WEB_CONCURRENCY` 改为 4。测试结束后按输出名称核对并清理专用数据。

~~~sh
(
  set -e
  export PGDATABASE="smoke_load_$(uv run --locked python -c 'from uuid import uuid4; print(uuid4().hex)')"
  createdb "$PGDATABASE"
  mkdir -p var
  LULLOMI_FILES=$(mktemp -d "$PWD/var/load-files.XXXXXX")
  export LULLOMI_FILES
  unset LULLOMI_BACKUPS
  printf '测试库 %s，附件目录 %s\n' "$PGDATABASE" "$LULLOMI_FILES"
  uv run --locked python manage.py migrate --noinput
  WEB_CONCURRENCY=1 uv run --locked python -m tests.concurrent_smoke
)
~~~

短时基线及适用范围见[验证记录](../../doc/15-后端实现与验证记录.md)。容器重建与独立恢复项目另用[部署验收脚本](tests/deployment_smoke.py)，详见[部署演练](../../deploy/README.md#隔离部署演练)。

## 站点备份

运行 `uv run --locked python manage.py site_backup` 生成全站副本，加 `--verify 目录` 检查摘要。还原必须另建空库和空附件目录，停用 API 和 Worker，切换 `PGDATABASE` 与 `LULLOMI_FILES` 后再执行 `uv run --locked python manage.py site_backup --restore 目录`。仅接受受信站点副本。作者级迁移通过 HTTP 的预览与提交接口完成。

## API 接入

[接口交接](../../doc/16-后端接口交接.md)包含合成稿、光标补全、自动辅助、写作预设、选区多稿采纳、冲突、两类事件流、拆书及原型编号。当前快照有 221 条路径、272 个操作、350 个模型定义。响应结构和传输类型由[契约测试](tests/test_contract.py)与[集成测试](tests/test_handoff.py)共同核对。

统一前缀 `/api/v1`。`GET /health/live` 和 `GET /health/ready` 分别检查存活与数据库就绪，契约由 `GET /openapi.json` 返回。HTTP 客户端需保留 Cookie。完整可执行请求见 [process_smoke.py](tests/process_smoke.py)。章纲版本、字段升级、引用排除、资料整理和拆书见[接口说明](../../doc/04-API接口规范.md)和[验证记录](../../doc/15-后端实现与验证记录.md)。

1. 请求 `GET /auth/csrf`，为每个写请求设置 `X-CSRFToken`。注册、登录均发送 JSON。登录后读取新 CSRF 值。注册响应中的恢复码仅显示一次，不记录到日志。
2. `POST /projects` 取得作品和主分支。分支下创建章节后读取 `GET …/draft`。保存发送 `PUT …/draft` 和 `{"plain_text":"潮声渐近。"}`，附原始 `If-Match` 和新的 `Idempotency-Key`。回执丢失时使用同键、同内容和同一基准重放。412 保留本地内容，重新读取再比较。409 表示版本、状态或幂等键冲突，按 code 分辨。
3. 旧稿通过 multipart 的 file 上传到 `POST /projects/{id}/imports/preview`，修正章节后向 `…/imports/{id}/commit` 提交 chapters。预览有效期 24 小时，取消用 `DELETE …/imports/{job_id}`。提交须带幂等键。`finalized_count` 默认 0，仅计新增独立章，已有章修订只追加草稿。导入不会产生分析任务。
4. 作者配置连接，明确开启作品外发后才可手动创建单章任务。请求体包含 kind、chapter_id、base_revision_id、model_profile_id、instruction。返回 202 后读取任务状态和事件流。运行结束时仍需作者采纳和定稿。默认关闭定稿提取，按书设置 memory-policy 可开启。
5. `GET …/tasks/{id}/events` 接收 SSE，重连传 `Last-Event-ID`。按任务与序号去重，收到 completed 后读候选列表。确认节点要求 `POST …/actions` 传 action 和 expected_generation。外部结果不明时禁止自动重发。
6. `POST /projects/{id}/exports` 可选 txt、markdown、backup。下载使用同一账号 `GET /files/{file_id}`。个人包默认排除拆书原件和完整分章，显式设置 include_study_source 后才携带。迁移包创建独立副本，不带登录凭据或模型授权。

~~~text
id: 2
event: started
data: {"task_id":"示例任务","seq":2,"generation":1,"data":{}}
~~~

错误响应示例为 `{"code":"draft_changed","message":"请读取最新草稿并保留本地修改","request_id":"示例请求","retryable":false}`。错误报告只需请求标识与状态，勿上传私稿、会话、邮件验证码和模型密钥。
