# Windows 原生整站启动入口

## 目的与范围

第 5 批 SD-21，关联 U15、P04 的应用启停部分，无新增工作流能力。按用户要求，以根目录 `lullomi.sh` 为参照新增 `lullomi.cmd`，复用 `deploy/native.py` 的配置、构建、快进更新、存活检查及日志。补齐 Windows 锁、工具路径和进程管理的差异，同步使用说明、离线验证和交付记录。保留原有 Unix 入口和部署人员手动维护数据库的约定；无数据库结构、初始化数据、迁移或备份格式变化，无需新增或执行 SQL。

## 验收条件

- 在 Windows CMD 或 PowerShell 中从其他目录调用脚本也能定位项目。`help`、`-h`、`--help` 成功；缺少、未知或多余参数返回 2；启动器缺失、配置错误等失败返回非零并给出提示。调用结束后保留原工作目录和退出码。
- `start` 按需构建并启动 Web/API 和 Worker，重复调用复用健康的当前版本；`restart` 重读配置并重启；`update` 只在本项目 Git 仓库中快进拉取后启动，失败保留原进程；`stop` 只停止本项目应用，保留数据，重复执行安全。并发启停互斥，失效的进程标记不能误停其他进程。
- 在临时目录使用合成配置和替身验证成功与拒绝路径，区分真实构建、应用进程和数据库联调的实测范围。启停脚本不处理数据库，不操作现有站点。核对改动、未跟踪文件和 `git diff --check`。

## 验证记录

2026-12-26，Windows x64，基线 `7c162a6`。原入口依赖 Unix 的 `fcntl`；从仓库外只输入文件名会找不到命令。已补充[完整路径示例](../../../deploy/README.md#启动与停止)。另复现 LF 换行会使 CMD 截断部分命令，根目录 `.gitattributes` 仅为 `lullomi.cmd` 指定 CRLF。

- `py -3 -I -X utf8 deploy/test_lullomi_windows.py -v` 通过 4 项。临时目录名含中文和空格，验证参数、生成模板后拒绝空地址、并发锁、过期 PID 不误停以及正确标记的模拟 Worker 收到 Ctrl+C 后退出。另在 CMD 和 PowerShell 核对帮助、跨盘符调用；限制 PATH 验证缺少 Python 和回退到 `python`；调用后目录、代码页与返回码符合预期。
- Git Bash 用临时 LF 副本运行 `sh deploy/test_lullomi.sh`，解释器替换为 `python -X utf8`，21 项通过。Unix 文件权限断言仅在 POSIX 生效。Ruff 按后端配置对 `deploy/native.py` 和 Windows 测试运行 `check`、`format --check`，通过；`git diff --check` 通过。
- 临时克隆关闭 `core.autocrlf` 后检出仍为 CRLF。`update` 从本地上游实际快进 `6883fd4 → 7c162a6`，随后因空配置按预期退出。没有拉取或重启现有站点。
- 合成站点 `db.example.com:15432/synthetic?sslmode=require`：uv 0.12.17、Python 3.13.15、Node.js 24.19、npm 11.17 按锁文件真实构建。临时 Worker 替身校验连接参数；真实 Web/API 启动、复用、非 Git 更新失败保留进程、换端口并改为 2 个 API 进程后重启、连续停止均通过。首页与存活接口各两次 HTTP 200，停止后端口关闭、PID 文件清除。见[交付记录](../../../doc/15-后端实现与验证记录.md#整站启动脚本)。

未连接用户数据库，未验证真实 Worker 轮询、数据库就绪、远端更新、Unix 实机或 P04 目标设备。Windows 目录权限由部署方限制。接入已有站点前恢复原配置和密钥，再单独验证数据库就绪与 Worker。回退前先用 Windows 入口停止应用，再还原本次脚本、测试和说明，保留配置、密钥和站点数据。
