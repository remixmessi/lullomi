#!/bin/sh
# 本机原生整站入口，可从任意目录调用。
set -eu
if [ "$#" -ne 1 ]; then
    echo '用法：./lullomi.sh start|stop|restart|update' >&2
    exit 2
fi
case "$1" in
    start|stop|restart|update) ;;
    -h|--help|help)
        cat <<'EOF'
用法：./lullomi.sh start|stop|restart|update
  start    从当前目录的最新源码构建并启动 Web/API 和 Worker
  stop     停止 Web/API 和 Worker，不操作数据库
  restart  重读 config.conf，使用当前源码重新启动
  update   从 Git 上游快进拉取，再执行 start
数据库脚本由部署人员手动执行。启停命令不检查、备份或迁移数据库。
默认 http://127.0.0.1:8000，数据库和端口在项目根目录 config.conf 配置。
本机数据与日志保存在 var/native/。详见 deploy/README.md。
EOF
        exit 0 ;;
    *) echo '用法：./lullomi.sh start|stop|restart|update' >&2; exit 2 ;;
esac
CDPATH='' cd -P "$(dirname "$0")"
command -v python3 >/dev/null || { echo 'Lullomi：需要 Python 3。' >&2; exit 1; }
exec python3 -I deploy/native.py "$1"
