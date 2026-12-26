@echo off
setlocal EnableExtensions DisableDelayedExpansion
for /f "tokens=2 delims=:" %%C in ('chcp') do set "previous_cp=%%C"
chcp 65001 >nul

if not [%2]==[] goto usage
for %%A in (help -h --help) do if "%~1"=="%%A" goto help
for %%A in (start stop restart update) do if "%~1"=="%%A" goto run

:usage
echo 用法：.\lullomi.cmd start^|stop^|restart^|update 1>&2
set "rc=2"
goto done

:help
echo 用法：.\lullomi.cmd start^|stop^|restart^|update
echo   start    从当前源码构建并启动 Web/API 和 Worker
echo   stop     停止 Web/API 和 Worker，不操作数据库
echo   restart  重读 config.conf，使用当前源码重新启动
echo   update   从 Git 上游快进拉取，再执行 start
echo 在 config.conf 中填写 PostgreSQL 服务器地址和账号，无需本机安装数据库。
echo 数据库脚本由部署人员手动执行。启停命令不检查、备份或迁移数据库。
echo 默认 http://127.0.0.1:8000，数据库和端口在项目根目录 config.conf 配置。
echo 本机数据与日志保存在 var/native/。详见 deploy/README.md。
set "rc=0"
goto done

:run
set "rc=1"
pushd "%~dp0" || goto done
py -3 -I -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 (
    set "launcher=py -3"
    goto launch
)
python -I -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if errorlevel 1 (
    echo Lullomi：需要 Python 3，请安装 Python 3.13 并将 py 或 python 加入 PATH。 1>&2
    popd
    goto done
)
set "launcher=python"

:launch
%launcher% -I -X utf8 deploy\native.py "%~1"
set "rc=%errorlevel%"
popd

:done
if defined previous_cp chcp %previous_cp% >nul
exit /b %rc%
