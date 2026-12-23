# Lullomi · 露洛米

面向个人作者的 AI 小说创作工作台，支持从新书起笔、导入旧稿续写，以及在手写与 AI 主笔之间切换。可在本机原生运行，连接已有 PostgreSQL 数据库。

**当前进度**　第二版 UI 和数据库设计 v1 已通过审核。[后端第 0～5 批独立交接](doc/15-后端实现与验证记录.md)后已进入 Web 联调。[审核整改与复测](specs/changes/review-reliability/spec.md)覆盖离线稿件、任务并发、旧稿导入、统计与备份。后端最新回归 321 项通过，契约包含 218 条路径和 269 个操作。同源生产构建通过 25 项前端单元测试和 94 项浏览器测试，覆盖账号找回、作品设置、旧稿分析、单章审稿与重试、拆书跨章对读、作品包恢复和站点备份等操作。上一轮内置 PostgreSQL 的整站镜像已在本机 ARM64 隔离环境完成备份与异库恢复。桌面客户端和目标 NAS 验收仍待完成。

## 整站启动

本机准备 Python 3.13、uv、Node.js 24 和 npm。脚本原生运行 Web、API 和 Worker，无需 Docker、Colima 或本机数据库服务。应用使用已有 PostgreSQL。首次部署或版本涉及数据库变更时，由部署人员[手动准备数据库](deploy/README.md#用脚本更新已有站点)。启停脚本不连接、检查、备份或迁移数据库。

先在根目录 `config.conf` 的 `[database]` 填写 `url`、`username`、`password`。例如 `url = postgresql://db.example.com:5432/lullomi`。缺少文件时可复制[配置模板](deploy/config.conf.example)，首次执行 `start` 也会自动生成模板并提示填写。`[web]` 的 `port` 默认是 `8000`。启动后打开[本机站点](http://127.0.0.1:8000)。详见[配置与备份说明](deploy/README.md#整站启动脚本)。

~~~sh
./lullomi.sh start     # 使用当前目录的最新源码启动
./lullomi.sh stop      # 停止本项目进程，保留数据
./lullomi.sh restart   # 应用新配置和本地代码变更
./lullomi.sh update    # 仅 Git 克隆可用，快进拉取后启动
~~~

## 项目导航

| 我想了解 | 从这里开始 |
| --- | --- |
| Web 启动与验证 | [运行 Web](apps/lullomi-web/README.md) · [实际覆盖与未验项](doc/17-Web实现与验证记录.md) · [142 张原型对照](doc/18-Web原型与验收对照.md) · [接口对照](doc/16-后端接口交接.md) |
| 后端安装、启动和验收 | [独立运行](apps/lullomi-server/README.md) · [验证记录](doc/15-后端实现与验证记录.md) · [后端部署](deploy/README.md) · [开发顺序](doc/10-分批开发计划.md) · [后端交付清单](doc/14-后端交付与验收清单.md) |
| 协作入口与贡献流程 | [AGENTS.md](AGENTS.md) · [CLAUDE.md](CLAUDE.md) · [贡献指南](CONTRIBUTING.md) |
| 定位代码与选择检查 | [按任务找实现和回归用例](doc/09-项目目录与开发规范.md#按任务找实现和回归用例) · [按变更类型选择检查](doc/09-项目目录与开发规范.md#5-每次变更与验证) |
| 设计依据 | [完整文档目录](doc/README.md) · [PRD](doc/01-产品需求文档.md) · [决策记录](doc/Lullomi-开发前决策记录.md) |
| 数据、接口与测试 | [数据库](doc/03-数据库详细设计.md) · [API](doc/04-API接口规范.md) · [测试与验收](doc/11-测试与验收.md) |
| 已审核的使用流程 | [离线原型](doc/UI原型/第二版/index.html) · [设计图清单](doc/UI原型/第二版/README.md) |

后端工作目录为 `apps/lullomi-server/`。数据库设计脚本仍只用于隔离的空白设计库，正式运行使用 Django 初始迁移一次安装 99 张业务表。
