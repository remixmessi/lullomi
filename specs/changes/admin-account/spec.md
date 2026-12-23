# 初始化管理员账号

## 目的与范围

第 5 批管理能力，补充原生部署完成后的首个可登录管理员账号。用户名固定为 admin，账号类型为 author，仅授予站点管理入口权限，保留私稿按作者归属隔离和 is_superuser = false 的约束。

本次只修改管理员初始化相关的建表 SQL，并在当时配置的数据库中创建账号。正式 Django 迁移的表结构和服务身份保持不变。

## 验收条件

- 目标数据库中存在唯一的有效账号 admin。
- 账号保存 Django 密码哈希，数据库、SQL 文件和日志均不出现明文初始密码。
- 账号为 account_kind = 'author'、is_staff = true、is_superuser = false。
- 使用初始凭据可以通过 /api/v1/auth/login，/api/v1/me 返回管理员账号信息。
- 管理员可以访问已定义的站点管理接口，普通作者仍不能访问这些接口。
- doc/数据库设计/01-建表设计.sql 提供空库初始化模板，密码哈希由执行者显式传入。

## 验证记录

2026-12-22。使用当时 config.conf 连接的数据库 查询账号表，确认原有 _worker 服务账号未改动，并新增唯一 admin。admin 为 author、有效、未删除、is_staff=true、is_superuser=false，password 列为 Django PBKDF2 哈希。

使用本机运行中的 API 完成 GET /api/v1/health/ready、GET /api/v1/auth/csrf、POST /api/v1/auth/login、GET /api/v1/me 和 GET /api/v1/admin/policy。返回状态依次为 200、200、200、200、200。登录后 /me 返回 username=admin 和 is_staff=true。API 与 Worker 进程仍在运行，存活检查返回 200。

静态检查确认建表 SQL 只包含 admin_password_hash 的 psql 参数占位符，没有写入本次初始密码或实际哈希。未在当前迁移库执行设计建表 SQL，也未重复执行完整 pytest。正式 Django 迁移文件未修改，因此未执行空库迁移回归。

## 风险与恢复

初始密码只在本次交付结果中告知一次，首次登录后应立即修改。若初始化失败，删除用户名为 admin 且由本次操作创建的账号即可恢复。现有 _worker 服务账号和业务数据不改动。
