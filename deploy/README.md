# Lullomi 部署与恢复

## 整站启动脚本

使用根目录的 [Windows 脚本](../lullomi.cmd)或 [macOS / Linux 脚本](../lullomi.sh)在本机原生运行整站。四条命令都不调用 Docker 或 Colima，也不读取 `.env`。服务器和 NAS 的[手动容器部署](#配置与启动)是独立入口。

本机准备 Python 3.13、uv、Node.js 24 和 npm。首次构建按锁文件安装项目依赖，依赖未缓存时需要联网。应用使用项目已有的 Psycopg 连接数据库，不安装、初始化或启停 PostgreSQL 服务。仅运行后端可按[后端说明](../apps/lullomi-server/README.md#在本地运行)独立操作。

### 本机配置

编辑根目录的 `config.conf`，该文件已被 Git 忽略。Windows 请限制配置与 `var/native/` 的访问权限，仅授权站点运行账号和管理员；macOS / Linux 将配置文件权限设为 `600`。若没有配置文件，可复制[配置模板](config.conf.example)到根目录并命名为 `config.conf`。首次运行 `start` 也会自动生成缺失的模板并提示填写。已有站点缺少配置时请恢复原文件。

首次启动前请部署人员在 PostgreSQL 服务器上准备专用空库，选择一种初始化方式。启停脚本只把连接参数传给应用，不访问数据库，也不判断库是否已初始化。填写模板中的数据库分区，保留其他分区。[使用 Django 迁移](../README.md#使用-django-迁移) · [全新库手动执行 SQL](../README.md#全新库手动执行-sql)

~~~ini
[database]
url = postgresql://db.example.com:5432/lullomi
username = lullomi
password = 填写数据库密码
~~~

`url` 包含主机、端口和库名，省略端口时为 `5432`。按服务器要求可加 `?sslmode=require` 或 `?sslmode=verify-full`，默认 `prefer`。账号和密码分开填写，值不用引号，密码中的 `#`、`$`、`%`、`=` 直接写原文。注释单独一行。请勿提交真实连接信息。

| 分区 | 填写方式 |
| --- | --- |
| `[web]` | `host` 和 `port` 默认是 `127.0.0.1` 和 `8000`。`workers` 默认 1，控制 API 进程数。`allowed_hosts` 用英文逗号分隔，保留 `127.0.0.1` 供健康检查。HTTPS 启用 `secure_cookie`，仅受信反代能连接应用时才启用 `trust_proxy`。 |
| `[storage]` | `files` 和 `backups` 支持绝对路径或相对项目根目录的路径，两者须独立。附件默认使用站点下的 `files`。Worker 备份目录留空时沿用已存在的站点 `backups` 目录，新站点默认不启用。 |
| `[security]` | 首次部署且本机无站点记录时，`secret` 和 `model_key` 留空可自动生成，保存到站点目录的 `keys.json`。接入已有站点前须恢复原密钥，分别对应 Django 签名和 Fernet 主密钥。`private_endpoints` 仅填写批准的内网模型地址。 |
| `[mail]` | 可选 SMTP 服务器、端口、账号、密码和发件人。使用 STARTTLS，默认 587。 |

认证限流配置位于 `[security]`。`register_limit` 默认每小时 5 次，`login_limit` 默认每 15 分钟 10 次。对应 Compose 的 `LULLOMI_REGISTER_LIMIT` 和 `LULLOMI_LOGIN_LIMIT`，均为正整数。账号和来源地址分别计数，成功与失败均计入，所有 API 实例保持配置一致。旧配置省略时沿用默认值。

默认采用直连地址。若多位用户经同一代理访问，需由最后一跳代理覆盖写入单个真实客户端 IP 到 `X-Real-IP`，并将该代理的实际直连 IP 加入 `real_ip_proxies`（Compose 为 `LULLOMI_REAL_IP_PROXIES`，多项用英文逗号分隔）。只信任不可被其他客户端共用的代理地址。未配置、来源不匹配、头部无效时均按直连地址合并计数。`trust_proxy` 仍只用于确认 HTTPS。公开入口另验 HTTPS 跳转、HSTS、`X-Frame-Options: DENY`、不同客户端地址的隔离和 429 响应。

### 启动与停止

Windows 在项目根目录的 CMD 或 PowerShell 中运行 `.\lullomi.cmd start`。下文所有 `./lullomi.sh` 都可替换为 `.\lullomi.cmd`，参数相同。确保 `py` 或 `python` 在 `PATH` 中，连接服务器上的 PostgreSQL 无需在 Windows 安装数据库或 `psql`。

从其他目录运行时，请提供完整路径。以带空格的路径为例，CMD 用 `"D:\My Apps\lullomi\lullomi.cmd" start`，PowerShell 用 `& "D:\My Apps\lullomi\lullomi.cmd" start`。可用 `--help` 查看用法，或在仓库根目录运行 `py -3 -I -X utf8 deploy/test_lullomi_windows.py` 做离线检查。

macOS / Linux 在项目根目录运行 `./lullomi.sh start`。

脚本只检查 `/api/v1/health/live` 和 Worker 进程。启动成功不代表数据库可用或结构已更新。部署人员需要单独检查服务就绪状态时，可执行 `curl --fail http://127.0.0.1:8000/api/v1/health/ready`。该接口会查询数据库，不会核对全部迁移。

默认打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。Web 静态资源和 API 共用端口。

| 命令 | 作用 |
| --- | --- |
| `./lullomi.sh start` | 使用当前目录的最新源码，按需构建并启动 Web/API 和独立 Worker。当前构建的进程已运行且 API 存活时保留现有进程。 |
| `./lullomi.sh stop` | 停止本项目的 Worker 和 API。保留数据、密钥、备份和日志。 |
| `./lullomi.sh restart` | 重读配置，源码或依赖锁有变化时重新构建，重启应用。 |
| `./lullomi.sh update` | 从当前 Git 分支的上游执行 `git pull --ff-only`，然后走 `start` 的启动流程。只有源文件的副本可使用其余三条命令。 |

**数据位置**　按主机、端口和库名分别使用 `var/native/external-*/`。切换连接不会迁移数据。旧容器卷保持原状，接回已有站点前请核实数据库、附件、密钥和备份相互匹配，避免两套 Worker 同时运行。单独安全保存配置、密钥及核验过的副本。排查故障看 `var/native/logs/` 下的 `build.log`、`api.log` 和 `worker.log`。

### 用脚本更新已有站点

四条命令都不检查数据库版本、迁移状态或备份工具，不执行 SQL、备份、校验或迁移。`update` 在快进拉取后会直接启动。无需变更数据库时可直接使用。涉及数据库变更时请分步操作，给人工执行脚本留出时间。

1. 核对目标版本和数据库变更清单，等在途任务完成，执行 `./lullomi.sh stop`。由部署人员备份数据库与附件并核验，核验失败时停止升级。
2. 取得目标代码。Git 克隆可单独执行 `git pull --ff-only`。核对库的实际版本和管理方式，按下文选择一条路径。已有库不能重跑根目录 `sql/` 的全量初始化。`doc/数据库设计/` 中的设计和验证 SQL 不参与部署。
3. 核对通过后运行 `./lullomi.sh start`，同步更新 API、Worker 和 Web。拉取或构建失败不会自动回滚数据库。需要回退时使用已核验的恢复点、原密钥和匹配版本，在隔离环境恢复并核对后再切换。

**Django 管理的库**　在 `apps/lullomi-server/` 按[后端配置](../apps/lullomi-server/README.md#检查与启动)连接目标库，核对 `uv run --locked python manage.py migrate --plan` 后执行 `uv run --locked python manage.py migrate --noinput`。再查计划确认没有待应用迁移。

**手动管理的库**　按[数据库变更记录](../README.md#数据库变更记录)从当前版本逐个执行尚未应用的增量 SQL。上一版全量库对应 0004，迁移历史为空。早期由 Django 建库、业务迁移仅登记 0001 和 0002、再手动执行历史 05 和 06 的站点也可继续按手动方式升级。两类库都需按[升级步骤](../README.md#已有库增量升级)核对连接、限流审计、智能体主表和任务约束，再在仓库根目录只执行[0004 → 0005](../sql/02-upgrade-0004-to-0005.sql)。此增量只需 PostgreSQL 客户端，保留已有迁移历史。缺少 0004 结构时不能直接套用。

~~~sh
psql -X -v ON_ERROR_STOP=1 -f sql/02-upgrade-0004-to-0005.sql
psql -X -v ON_ERROR_STOP=1 -c "SELECT conname, convalidated FROM pg_constraint WHERE conrelid='lullomi.task'::regclass AND conname IN ('task_check2', 'ck_task_scope')"
~~~

预期仅返回 `ck_task_scope | t`。重复运行、迁移历史不符、旧库缺少必要结构或存量任务不符合新约束时脚本会退出并回滚。核对版本和数据，升级成功后才能启动新版服务。

**旧版限流表**　迁移 0003 保留旧键、窗口和次数。建索引会占用任务事件表的写锁。回退到 0002 时新增审计信息会丢失。历史记录中的 05 指当时的限流审计和任务轮转 SQL，对应 Django 0003。

以下补登记说明只适用于仍由 Django 管理且仅手工执行过 05 的旧库。已经手动完成 05、06 并选择继续手动升级的库无需补登记，不要直接切换到自动迁移。历史脚本不会登记 Django 迁移历史。再次运行自动迁移或启动 Compose 前，先核对当前库、0002 记录、05 的全部结构和约束，确认计划中仅需登记已执行的这一步。仅在上述核对一致且 0003 尚未登记时，部署人员才可用 `python manage.py migrate domains 0003_review_controls --fake` 补记并复核计划。纯手动库不需要此步骤。未确认一致时不要跳过迁移或重复执行 05。

Worker 的计划备份和站点内手动备份独立运行。启用这些功能时，部署人员需在应用 PATH 中提供兼容的 `pg_dump`，也可使用已有的 `var/native/pg-client/bin` 私有目录。备份工具的版本与可用性由部署人员确认。

### 回退数据库版本 0005

先停写并核验备份。若 `SELECT count(*) FROM lullomi.task WHERE scope = 'personal';` 返回非零，旧约束无法接纳这些任务。保留当前库和附件，在隔离环境用升级前备份、密钥与匹配代码恢复，核对备份后产生的数据再决定切换。不得删除对话强行降级。

仅当库仍为 0005 且没有个人任务时，Django 管理库核对反向计划后使用 `python manage.py migrate domains 0004_agent_definition`。手动库需要回退时，在连接原库的 `psql -X -v ON_ERROR_STOP=1` 中执行以下事务。旧约束会再次校验全部任务。失败时回滚并保持停写，成功后核对恢复了 `task_check2` 再启动匹配的旧代码。

~~~sql
BEGIN;
SET LOCAL search_path TO pg_catalog;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.django_migrations) AND
       ARRAY(SELECT name::text FROM public.django_migrations WHERE app = 'domains' ORDER BY name)
           <> ARRAY['0001_initial', '0002_rate_limit_bucket'] THEN
        RAISE EXCEPTION 'Django 管理库请使用反向迁移';
    END IF;
END;
$$;
ALTER TABLE lullomi.task
    DROP CONSTRAINT ck_task_scope,
    ADD CONSTRAINT task_check2 CHECK (
        (scope = 'project' AND project_id IS NOT NULL AND branch_id IS NOT NULL
         AND study_id IS NULL AND kind <> 'study')
        OR (scope = 'study' AND project_id IS NULL AND branch_id IS NULL
            AND study_id IS NOT NULL AND kind = 'study' AND chapter_id IS NULL
            AND base_revision IS NULL AND flow_version_id IS NULL)
    );
COMMENT ON TABLE lullomi.task IS '作品与拆书任务的互斥归属';
COMMIT;
~~~

## 配置与启动

**以下为手动 Docker Compose 部署。** 适用服务器或 NAS。API 默认只发布在本机 8000 端口，数据库、附件和整站备份分卷保存。以下命令在仓库根目录执行。两份 Compose 已使用独立 Compose 5.8.1 和 Docker Engine 29.5.2 在隔离 Linux 环境完成部署演练。ARM64 使用原生指令，AMD64 由 QEMU 模拟。[实测结果](../doc/15-后端实现与验证记录.md#4-迁移边界与交接条件)另列目标硬件验证项。

先按 [后端运行说明](../apps/lullomi-server/README.md) 生成独立随机值。复制 `deploy/.env.example` 为 `deploy/.env` 并限制权限为 600。必填 `PGPASSWORD`、`LULLOMI_SECRET`、`LULLOMI_MODEL_KEY`，保留健康检查使用的 `127.0.0.1` 并将实际域名加入 `LULLOMI_HOSTS`。密钥和配置单独保管，不能只保留数据库副本。不要将展开后的 Compose 配置写入公开日志。

~~~sh
docker compose --env-file deploy/.env -f deploy/compose.yaml config --quiet
docker compose --env-file deploy/.env -f deploy/compose.yaml up -d --build
docker compose --env-file deploy/.env -f deploy/compose.yaml ps
curl --fail http://127.0.0.1:8000/api/v1/health/ready
~~~

默认使用带 pgvector 的 PostgreSQL 16，数据库不向宿主机发布端口。构建只复制运行代码、迁移和锁文件，排除宿主机虚拟环境、测试文件与个人配置。以 UID 10001 核对虚拟环境、Django、Psycopg 和 Uvicorn。仅 API 启动入口执行迁移。Worker 复用后端镜像，等待 API 就绪后处理队列，维护任务约每 30 秒检查一次。升级时避免同时启动两个迁移入口。外接数据库改用 `-f deploy/compose.external.yaml`，配置独立数据库的 `PGHOST`、`PGPORT`、`PGDATABASE`、`PGUSER` 和 `PGPASSWORD`。应用账号需要创建 schema、表、函数和触发器的权限。默认构建使用 PG_TOOLS_IMAGE=pgvector/pgvector:pg16 提供 pg_dump 和 pg_restore。外接库应改用与服务端同主版本、含 PG_MAJOR 和标准 Debian 路径的 PostgreSQL 镜像，再重新构建。构建步骤分别启动两个命令检查动态库，部署后用实际转储与空库恢复确认兼容性。

NAS 上用私有持久化卷，绑定目录时给应用 UID 10001 授予附件与备份目录读写权限。数据库卷权限按数据库镜像用户配置。禁止把私稿目录映射到静态服务。反向代理需保留 Host、终止 TLS、覆盖客户端提供的 X-Forwarded-Proto，关闭 SSE 缓冲并允许长连接。仅在代理受信且客户端无法绕过代理时设置 `LULLOMI_TRUST_PROXY=1`。HTTPS 保持安全 Cookie，纯 HTTP 仅用于本机隔离测试。

首次部署先通过 [v1 会话流程](../doc/16-后端接口交接.md)注册管理员本人账号，核对 `GET /api/v1/me` 的 UUID，再执行 `docker compose --env-file deploy/.env -f deploy/compose.yaml exec api python manage.py grant_admin UUID`。没有通用管理员密码。外接库用对应文件。HTTPS 下保持 `LULLOMI_SECURE=1`。

`GET /api/v1/admin/policy` 的 `recommendation` 按 API 可见 CPU 和内存推荐档位，读取可见的 cgroup v1/v2 限额，未知或低于 2 核 2 GiB 时不推荐。A、B、C 建议门槛分别为 2 核 2 GiB、2 核 4 GiB、8 核 16 GiB。API 与 Worker 分配不同时要结合实际可用资源决定。初始配置 B 档 2 个任务不自动变化。管理员切换档位默认使用 1、2、8，可显式设置 `worker_limit` 覆盖。队首达到全站限额后保留排队记录。维护线程独立，停机先停止领取，再等待在途任务，默认宽限 90 秒。中断后核对不明调用。

`WEB_CONCURRENCY` 只控制 Uvicorn 进程，默认 1。多进程可按[并发基线](../apps/lullomi-server/README.md#http-并发基线)对照 4 进程，先核对连接数和内存。`LULLOMI_HTTP_PORT` 调整宿主机端口，容器始终使用 8000。`LULLOMI_IMAGE` 可给每个发布版本独立标签。换环境文件时同时指定 Compose 的 `--env-file` 和绝对路径 `LULLOMI_ENV_FILE`，确保插值与服务容器读取同一份配置。使用干净的部署终端，清除可能覆盖文件的旧数据库和应用环境变量。

### 可选 Web 同源部署

沿用上面的私有环境。内置库使用第一组，外接库使用第二组，选择一组即可。site 构建阶段用 Node 24 和 npm ci 编译 Web，API 和 Worker 共用整站镜像。入口仍是同一端口。仅 API 提供页面、静态资源及 /api/v1 接口。可用 LULLOMI_SITE_IMAGE 指定整站镜像标签。

~~~sh
docker compose --env-file deploy/.env -f deploy/compose.yaml -f deploy/compose.web.yaml config --quiet
docker compose --env-file deploy/.env -f deploy/compose.yaml -f deploy/compose.web.yaml up -d --build
~~~

~~~sh
docker compose --env-file deploy/.env -f deploy/compose.external.yaml -f deploy/compose.web.yaml config --quiet
docker compose --env-file deploy/.env -f deploy/compose.external.yaml -f deploy/compose.web.yaml up -d --build
~~~

两种配置的服务、构建目标和标签已检查。内置库整站镜像已通过[本机 ARM64 启动验证](../doc/15-后端实现与验证记录.md#整站启动脚本)，外接库整站启动和目标 NAS 仍待验证。可按 [Web 运行说明](../apps/lullomi-web/README.md)构建 dist 后指定 LULLOMI_WEB_ROOT 验证同源运行。构建后检查首页、刷新深链接、静态资源与 API 就绪状态。回退时沿用相同项目名和数据卷、去掉 Web 叠加文件，按上方独立后端命令重建服务。若同时跨版本升级，先按下文完成备份与迁移评估。

### 双架构离线构建

具备两种平台能力的 Buildx 构建器可将两种架构输出到私有 OCI 文件，不推送仓库。下列双平台 OCI 文件打包命令留作离线分发参考。此次实测分别构建和加载两个架构的镜像。例中的输出目录必须为本次新建，避免覆盖已有产物。分别在原生设备用匹配架构的镜像验证两套部署。单架构本机直接使用上面的 Compose 构建即可。

~~~sh
(
  set -e
  output=$(mktemp -d)
  docker buildx inspect --bootstrap
  docker buildx build --platform linux/amd64,linux/arm64 -f deploy/Dockerfile \
    -t lullomi-server:0.1.0 --output "type=oci,dest=$output/lullomi-server.oci.tar" .
  printf '镜像目录 %s\n' "$output"
)
~~~

## 备份、升级和回退

在站点管理的「备份与恢复」可设置每日完整备份的执行时间和日、周、月保留份数。时间以 UTC 为准，默认 00:00。Worker 在到点后首次维护时执行，错过计划后可在当天补做。当日已有校验通过的自动备份时不再重复，修改时刻从次日生效。手动备份独立排队，不受计划时刻限制。恢复点列表按浏览器本机时间展示。

Worker 按顺序独立执行注销清理、过期文件清理、旧备份清理重试和备份。单项异常会记录失败步骤，后续步骤继续运行。未提交的导入预览在 24 小时后过期，旧预览按创建时间计算。已提交或仍被引用的原件保留。清理先提交 `cleanup_pending` 标志，随后再删除磁盘文件。备份占用或物理删除失败时，保留标志以便后续维护重试。自动备份轮换只处理经过核验的托管副本，移入 `.retired-<id>` 后删除，若删除失败，下一轮维护会在备份前重试，当天已备份或新备份失败也不影响重试。三个待清理队列各按更新时间和 ID 排序，每轮各取最多 100 条，删除失败的记录排到队尾。若清理反复失败，检查挂载、写权限及磁盘空间。不要手动清空备份或稿件卷。

API 和 Worker 应配置相同的 LULLOMI_BACKUPS。该目录必须独立于 LULLOMI_FILES，两者不可相同或互相包含。网页仅显示目录配置状态，仍需验证写权限、空间和转储工具。管理员可通过 `POST /api/v1/admin/backups` 排队，等待 Worker 校验通过后预览清单。完整副本由部署者管理。换版前暂停新任务，等在途调用完成后停 API，手动备份并核对清单。以下 `BUNDLE` 取命令输出的目录名。

~~~sh
docker compose --env-file deploy/.env -f deploy/compose.yaml exec worker python manage.py site_backup
docker compose --env-file deploy/.env -f deploy/compose.yaml exec worker python manage.py site_backup --verify /srv/backups/BUNDLE
~~~

备份命令在锁繁忙时返回非零退出码并提示 backup_busy。等待当前备份结束后再执行，只有成功返回的目录才能用于校验。副本含 PostgreSQL 自定义格式转储、附件与 SHA-256 清单。校验失败则停止升级，保留原库、原卷、旧镜像和独立密钥。核验成功后另存一份受限副本，再部署新镜像。禁止以清卷方式升级。校验摘要只能检测内容是否一致，恢复只用自己控制的可信备份。

恢复在隔离的全新数据库及空附件卷执行。先准备权限 600 的 `deploy/.env.restore`，保留备份对应的应用密钥，选用独立空库、未占用端口及与副本匹配的镜像标签。选择未使用过的项目名隔离卷。将 `/absolute/backup` 换为已验证且 UID 10001 可读的副本目录。外接库时省略启动 db 的命令，改用外接配置并先核实目标库为空。`--no-deps` 可防止 API 先迁移空库。

~~~sh
(
  set -e
  export LULLOMI_ENV_FILE="$PWD/deploy/.env.restore"
  docker compose -p lullomi-restore --env-file "$LULLOMI_ENV_FILE" -f deploy/compose.yaml config --quiet
  docker compose -p lullomi-restore --env-file "$LULLOMI_ENV_FILE" -f deploy/compose.yaml up -d --wait db
  docker compose -p lullomi-restore --env-file "$LULLOMI_ENV_FILE" -f deploy/compose.yaml run --rm --no-deps -v /absolute/backup:/restore:ro worker python manage.py site_backup --restore /restore
)
~~~

恢复会注销会话、暂停排队项、把执行中的调用标为待核对、撤销模型和作品外发授权。还要与备份之后的注销清单比对，确认已注销账号不会重新开放。核对稿件、附件、模型主密钥和旧任务，再启动服务。回退使用与该副本匹配的旧镜像，验证新副本可读写后才切流。附件先在目标卷私有子目录复制并校验。若 `pg_restore` 失败且单事务已回滚、暂存已清理，确认目标库和卷仍为空后可原地重试。若数据库已经提交、文件切换中断或清理失败，保留现场，在新的空库和空目录重试。当前没有业务结构的破坏性逆迁移。

停止服务使用 `docker compose --env-file deploy/.env -f deploy/compose.yaml stop`。突然停机后外部请求可能已发送，过期租约进入待核对状态，避免重复计费。新自动备份完成校验后，按 UTC 自然日、ISO 周和自然月分别保留最新一份，默认保留 14 天、8 周、6 个月的并集。管理员可修改站点策略的 `retention`。手动备份及旧版无自动标记的副本由部署者自行管理。备份容量仍需单独监控。

## 隔离部署演练

只在全新的本机验收项目使用[HTTP 演练脚本](../apps/lullomi-server/tests/deployment_smoke.py)。它会注册随机合成作者，导入并定稿一章。验收项目允许公开注册，关闭邮箱验证，仅在回环测试设置 `LULLOMI_SECURE=0`，使用独立密钥、数据库、镜像标签和卷。假设源端口 18000、恢复端口 18001，命令中的 `state` 指向私有目录内的临时文件，含合成登录资料。保留在当前终端，勿提交、打印或分享。宿主机需要 Python 3.13 和 uv。

1. 按启动步骤运行独立项目。新建 `state_dir=$(mktemp -d)`，设置 `state="$state_dir/check.json"`。执行 `uv run --directory apps/lullomi-server --locked python -m tests.deployment_smoke seed 18000 "$state"`。在下一步写入之前停 API，按上文创建并校验站点备份，记录恢复点。
2. 只重建该项目的应用容器，保留数据库和所有卷。用同一组 Compose 参数执行 `up -d --force-recreate --wait api worker`。运行上一步的命令，将 `seed` 改为 `check`，核对附件、定稿、重登、追加草稿及同键重放。升级时先停止旧版派发，使用新标签，迁移完成后再启 Worker。禁止两个版本同时消费同一队列。
3. 从另一个空库和空附件卷开始计时，按恢复步骤使用原版镜像。核对后仍用同一恢复项目参数执行 `up -d --wait api worker`。将命令末尾改为 `restored 18001 "$state"`，核对备份中的定稿、原件和新增保存。记录到首次成功写入的总时长。脚本只打印 HTTP 部分耗时。旧会话、排队任务和外发授权另见[恢复专项脚本](../apps/lullomi-server/tests/recovery_smoke.py)。
4. 每种架构和数据库组合单列镜像版本、设备、数据量、恢复点、恢复时长、登录与保存结果。测试后仅清理本次新建的合成项目与临时登录资料。保留原站点、旧镜像及受保护副本。已完成两种架构各四组隔离演练，实际设备、正式版本升级与大库恢复仍需复测。
