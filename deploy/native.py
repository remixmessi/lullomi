"""原生运行 Web/API 和 Worker，数据库维护由部署人员单独执行。"""

import base64
import configparser
import hashlib
import http.client
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess as sp
import sys
import time
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
else:
    import fcntl

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "var/native"
CURRENT = STATE / "current"
LISTENER = STATE / "listener.json"
LOGS = STATE / "logs"
CONFIG = ROOT / "config.conf"
SERVICES = ("worker", "api")
VENV_PYTHON = ".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python"
NPM = "npm.cmd" if os.name == "nt" else "npm"


def run(*args, cwd=ROOT, capture=False, **kwargs):
    if capture:
        kwargs["stdout"] = sp.PIPE
    return sp.run(args, cwd=cwd, check=True, text=True, stdin=sp.DEVNULL, **kwargs).stdout


def write(path, value):
    pending = path.with_suffix(".tmp")
    pending.write_text(value, encoding="utf-8")
    pending.replace(path)


def pull():
    git = sp.run(
        ["git", "rev-parse", "--show-toplevel"],
        check=False,
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    if git.returncode or Path(git.stdout.strip()).resolve() != ROOT:
        raise RuntimeError("当前目录没有本项目的 Git 仓库，不能拉取更新。原生启停仍可使用。")
    run("git", "pull", "--ff-only")


def node_env():
    nvm = Path(os.environ.get("NVM_DIR", Path.home() / ".nvm"))
    candidates = [
        shutil.which("node"),
        *sorted((nvm / "versions/node").glob("v24.*/bin/node"), reverse=True),
        "/opt/homebrew/opt/node@24/bin/node",
        "/usr/local/opt/node@24/bin/node",
    ]
    for node in candidates:
        if node and Path(node).is_file() and run(node, "-v", capture=True).startswith("v24."):
            return dict(os.environ, PATH=f"{Path(node).parent}{os.pathsep}{os.environ['PATH']}")
    raise RuntimeError("需要 Node.js 24 和 npm，请检查 PATH 或 nvm 安装。")


def prepare(old):
    # 只在闲置目录构建，拉取、依赖变动和失败的构建均不修改运行中的版本。
    sources = {
        "server": (
            "manage.py",
            "pyproject.toml",
            "uv.lock",
            "config",
            "common",
            "domains",
            "adapters",
            "worker",
        ),
        "web": (
            "src",
            "index.html",
            "tsconfig.json",
            "vite.config.ts",
            "package.json",
            "package-lock.json",
        ),
    }
    digest = hashlib.sha256()
    files = {}
    for part, names in sources.items():
        base = ROOT / f"apps/lullomi-{part}"
        for name in names:
            item = base / name
            for path in sorted(item.rglob("*")) if item.is_dir() else [item]:
                if (
                    path.is_dir()
                    or "__pycache__" in path.parts
                    or path.suffix == ".pyc"
                    or path.name == ".DS_Store"
                ):
                    continue
                relative = Path(part) / path.relative_to(base)
                files[relative] = path
                digest.update(
                    str(relative).encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest()
                )
    release = STATE / ("site-b" if old == STATE / "site-a" else "site-a")
    for candidate in (old, release):
        if (
            candidate
            and (candidate / "ready").is_file()
            and (candidate / "ready").read_text() == digest.hexdigest()
            and (candidate / "server" / VENV_PYTHON).is_file()
            and (candidate / "web/dist/index.html").is_file()
        ):
            return candidate
    if not shutil.which("uv"):
        raise RuntimeError("请安装 uv 以按锁文件准备 Python 3.13 环境。")
    node = node_env()
    print("正在准备原生 Python 环境并构建 Web，详情见 var/native/logs/build.log。", flush=True)
    if release.exists():
        shutil.rmtree(release)
    for relative, path in files.items():
        target = release / relative
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(path, target)
    with (LOGS / "build.log").open("w") as log:
        run(
            "uv",
            "sync",
            "--locked",
            "--no-dev",
            "--no-install-project",
            cwd=release / "server",
            env=dict(os.environ, UV_PROJECT_ENVIRONMENT=str(release / "server/.venv")),
            stdout=log,
            stderr=log,
        )
        run(
            NPM,
            "ci",
            "--include=dev",
            "--no-fund",
            "--no-audit",
            "--prefer-offline",
            cwd=release / "web",
            env=node,
            stdout=log,
            stderr=log,
        )
        run(NPM, "run", "build", cwd=release / "web", env=node, stdout=log, stderr=log)
    shutil.rmtree(release / "web/node_modules")
    (release / "ready").write_text(digest.hexdigest())
    return release


FIELDS = {
    "web": {
        "host": "LULLOMI_HTTP_HOST",
        "port": "LULLOMI_HTTP_PORT",
        "allowed_hosts": "LULLOMI_HOSTS",
        "workers": "WEB_CONCURRENCY",
        "secure_cookie": "LULLOMI_SECURE",
        "trust_proxy": "LULLOMI_TRUST_PROXY",
    },
    "database": {"url": "DATABASE_URL", "username": "PGUSER", "password": "PGPASSWORD"},
    "storage": {"files": "LULLOMI_FILES", "backups": "LULLOMI_BACKUPS"},
    "security": {
        "secret": "LULLOMI_SECRET",
        "model_key": "LULLOMI_MODEL_KEY",
        "private_endpoints": "LULLOMI_PRIVATE_ENDPOINTS",
        "register_limit": "LULLOMI_REGISTER_LIMIT",
        "login_limit": "LULLOMI_LOGIN_LIMIT",
        "real_ip_proxies": "LULLOMI_REAL_IP_PROXIES",
    },
    "mail": {
        "host": "EMAIL_HOST",
        "port": "EMAIL_PORT",
        "user": "EMAIL_HOST_USER",
        "password": "EMAIL_HOST_PASSWORD",
        "from": "DEFAULT_FROM_EMAIL",
    },
}


def config():
    if not CONFIG.exists():
        if CURRENT.exists():
            raise RuntimeError("缺少根目录 config.conf，请恢复原配置。")
        with CONFIG.open("x", encoding="utf-8") as f:
            f.write((ROOT / "deploy/config.conf.example").read_text(encoding="utf-8"))
    parser = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    try:
        parser.read_string(CONFIG.read_text(encoding="utf-8-sig"))
    except configparser.Error as exc:
        line = getattr(exc, "lineno", None)
        place = f"第 {line} 行" if line else ""
        raise RuntimeError(f"config.conf {place}格式错误或字段重复。") from None
    if parser.defaults() or set(parser.sections()) - FIELDS.keys():
        raise RuntimeError("config.conf 存在未知分区，请对照 deploy/config.conf.example。")
    cfg = {}
    for section, fields in FIELDS.items():
        if not parser.has_section(section) or parser[section].keys() - fields.keys():
            raise RuntimeError(f"请检查 config.conf 的 [{section}] 分区及字段。")
        for key, target in fields.items():
            value = parser.get(section, key, fallback="")
            if key in ("port", "workers") and not (
                value.isascii() and value.isdigit() and 1 <= int(value) <= 65535
            ):
                raise RuntimeError(f"请检查 config.conf 的 {section}.{key}。")
            cfg[target] = value
    cfg.update(database_url(cfg.pop("DATABASE_URL")))
    if not cfg["PGUSER"]:
        raise RuntimeError("请填写 config.conf 的 database.username。")
    if any(cfg[k] not in ("0", "1") for k in ("LULLOMI_SECURE", "LULLOMI_TRUST_PROXY")):
        raise RuntimeError("web.secure_cookie 和 web.trust_proxy 只能是 0 或 1。")
    cfg["LULLOMI_HOSTS"] = ",".join(h.strip() for h in cfg["LULLOMI_HOSTS"].split(","))
    if not cfg["LULLOMI_HTTP_HOST"] or "127.0.0.1" not in cfg["LULLOMI_HOSTS"].split(","):
        raise RuntimeError("请填写 web.host，在 web.allowed_hosts 中保留 127.0.0.1 供健康检查。")
    return cfg


def database_url(value):
    # 凭据分开填写。只接受单个数据库和明确支持的参数，避免连接与备份目标不一致。
    try:
        url = urlsplit(value.removeprefix("jdbc:"))
        host = url.hostname
        port = 5432 if url.port is None else url.port
        name = unquote(url.path.removeprefix("/"), errors="strict")
        options = parse_qsl(url.query, keep_blank_values=True, strict_parsing=True)
        sslmode = dict(options).get("sslmode", "prefer")
        if (
            url.scheme not in {"postgresql", "postgres"}
            or not host
            or "," in host
            or any(ch.isspace() for ch in host)
            or url.username is not None
            or url.netloc.endswith(":")
            or not port
            or not name.strip()
            or any(ch in name for ch in ("/", "=", "\x00"))
            or url.fragment
            or options not in ([], [("sslmode", sslmode)])
            or sslmode not in {"disable", "allow", "prefer", "require", "verify-ca", "verify-full"}
        ):
            raise ValueError
    except ValueError:
        raise RuntimeError(
            "请检查 config.conf 的 database.url，格式为 postgresql://主机:端口/库名，"
            "可选 ?sslmode=require。账号和密码请单独填写。"
        ) from None
    return {"PGHOST": host, "PGPORT": str(port), "PGDATABASE": name, "PGSSLMODE": sslmode}


def pg_environment(cfg):
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("PG", "UVICORN_", "PYTHON", "LULLOMI_", "EMAIL_"))
        and k != "DEFAULT_FROM_EMAIL"
    }
    env.update({k: v for k, v in cfg.items() if k.startswith("PG")}, PGCONNECT_TIMEOUT="4")
    return env


def app_environment(cfg):
    pg = pg_environment(cfg)
    target = json.dumps([pg[k] for k in ("PGHOST", "PGPORT", "PGDATABASE")])
    site = STATE / ("external-" + hashlib.sha256(target.encode()).hexdigest()[:16])
    path = site / "keys.json"
    if path.exists():
        keys = json.loads(path.read_text())
        if (cfg["LULLOMI_SECRET"] and cfg["LULLOMI_SECRET"] != keys["secret"]) or (
            cfg["LULLOMI_MODEL_KEY"] and cfg["LULLOMI_MODEL_KEY"] != keys["model"]
        ):
            raise RuntimeError("config.conf 与站点保存的原密钥不一致，请核对 [security]。")
    else:
        # 只用本地记录识别旧站点。异机接入须事先恢复原密钥。
        if (CURRENT.exists() or site.exists()) and not (
            cfg["LULLOMI_SECRET"] and cfg["LULLOMI_MODEL_KEY"]
        ):
            raise RuntimeError(f"请恢复原密钥文件 {path}。")
        keys = {
            "secret": cfg["LULLOMI_SECRET"] or secrets.token_urlsafe(64),
            "model": cfg["LULLOMI_MODEL_KEY"]
            or base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        }
    env = dict(pg, **{k: v for k, v in cfg.items() if not k.startswith("PG") and v})
    env["LULLOMI_SECRET"] = keys["secret"]
    env["LULLOMI_MODEL_KEY"] = keys["model"]
    if (
        len(env["LULLOMI_SECRET"]) < 40
        or len(base64.urlsafe_b64decode(env["LULLOMI_MODEL_KEY"])) != 32
    ):
        raise RuntimeError("请检查签名及模型密钥格式。")
    env["DJANGO_SETTINGS_MODULE"] = "config.settings"
    files = (ROOT / cfg["LULLOMI_FILES"]).resolve() if cfg["LULLOMI_FILES"] else site / "files"
    backups = (
        (ROOT / cfg["LULLOMI_BACKUPS"]).resolve() if cfg["LULLOMI_BACKUPS"] else site / "backups"
    )
    if files == backups or backups in files.parents or files in backups.parents:
        raise RuntimeError("附件目录与备份目录必须相互独立。")
    if not path.exists():
        site.mkdir(exist_ok=True)
        write(path, json.dumps(keys))
    files.mkdir(parents=True, exist_ok=True)
    env["LULLOMI_FILES"] = str(files)
    # 只透传 Worker 的备份配置，保留已有站点的默认备份目录。
    if cfg["LULLOMI_BACKUPS"] or backups.is_dir():
        env["LULLOMI_BACKUPS"] = str(backups)
        client_bin = STATE / "pg-client/bin"
        if client_bin.is_dir():
            env["PATH"] = os.pathsep.join(filter(None, (env["PATH"], str(client_bin))))
    return env


def windows_identity(pid, name):
    # 虚拟环境的 python.exe 可能是转发进程，按启动时间识别，防止 PID 复用。
    query_and_sync = 0x1000 | 0x100000  # PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE
    handle = wintypes.HANDLE(kernel32.OpenProcess(query_and_sync, False, pid))
    if not handle:
        if ctypes.get_last_error() in (5, 87):  # 无权访问或进程不存在
            return None
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if kernel32.WaitForSingleObject(handle, 0) == 0:
            return None
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            raise ctypes.WinError(ctypes.get_last_error())
        stamp = f"{os.path.normcase(ROOT)}:{name}:{pid}".encode() + bytes(times[0])
        return hashlib.sha256(stamp).hexdigest()
    finally:
        kernel32.CloseHandle(handle)


def identity(pid, name):
    if pid <= 1 or pid > 0xFFFFFFFF:
        return None
    if os.name == "nt":
        return windows_identity(pid, name)
    result = sp.run(
        ["ps", "-ww", "-p", str(pid), "-o", "lstart=,command="],
        check=False,
        capture_output=True,
        text=True,
        env=dict(os.environ, LC_ALL="C"),
    )
    expected = "manage.py worker" if name == "worker" else "-m uvicorn config.asgi:application"
    if result.returncode or expected not in result.stdout:
        return None
    # macOS 的 Python 启动器会在 exec 时更换可执行文件路径，启动时间和应用参数保持不变。
    stamp = result.stdout[:24] + result.stdout[result.stdout.index(expected) :]
    return hashlib.sha256(stamp.encode()).hexdigest()


def running(name):
    path = STATE / f"{name}.pid"
    marker = STATE / f"{name}.identity"
    if path.exists():
        value = path.read_text().strip()
        if value.isdigit() and marker.exists() and identity(int(value), name) == marker.read_text():
            return int(value)
        path.unlink()
        marker.unlink(missing_ok=True)
    return None


def interrupt_windows(name, pid):
    # 辅助进程不继承调用方的控制台，只向本服务的独立控制台发 Ctrl+C。
    if name not in SERVICES or running(name) != pid:
        return
    if not kernel32.AttachConsole(pid):
        if running(name) == pid:
            raise RuntimeError(f"无法连接 {name} 的控制台。")
        return
    if running(name) == pid and not (
        kernel32.SetConsoleCtrlHandler(None, True) and kernel32.GenerateConsoleCtrlEvent(0, 0)
    ):
        raise RuntimeError(f"无法通知 {name} 停止。")


def request_stop(name, pid):
    if os.name == "nt":
        run(
            sys.executable,
            "-I",
            "-X",
            "utf8",
            __file__,
            "--interrupt",
            name,
            str(pid),
            creationflags=sp.DETACHED_PROCESS,
        )
    else:
        os.kill(pid, signal.SIGTERM)


def stop_apps():
    for name in SERVICES:
        pid = running(name)
        if not pid:
            continue
        try:
            request_stop(name, pid)
        except ProcessLookupError:
            continue
        until = time.monotonic() + 90
        while running(name):
            if time.monotonic() >= until:
                raise RuntimeError(f"{name} 仍在处理任务，请稍后重试 stop。")
            time.sleep(0.2)


def live(host, port):
    conn = http.client.HTTPConnection(host, port, timeout=2)
    try:
        conn.request("GET", "/api/v1/health/live", headers={"Host": "127.0.0.1"})
        response = conn.getresponse()
        return response.status == 200 and json.loads(response.read()).get("status") == "live"
    except (OSError, http.client.HTTPException, ValueError):
        return False
    finally:
        conn.close()


def launch(release, env, host, port, services):
    server = release / "server"
    commands = {
        "api": [
            "-m",
            "uvicorn",
            "config.asgi:application",
            "--host",
            host,
            "--port",
            str(port),
            "--no-proxy-headers",
            "--no-access-log",
        ],
        "worker": ["manage.py", "worker"],
    }
    for name, args in commands.items():
        if name not in services:
            continue
        with (LOGS / f"{name}.log").open("a") as log:
            proc = sp.Popen(
                [server / VENV_PYTHON, *args],
                cwd=server,
                env=dict(env, LULLOMI_WEB_ROOT=str(release / "web/dist")),
                stdin=sp.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=os.name != "nt",
                creationflags=sp.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        try:
            stamp = None
            identity_deadline = time.monotonic() + 3
            while proc.poll() is None:
                stamp = identity(proc.pid, name)
                if stamp or time.monotonic() >= identity_deadline:
                    break
                time.sleep(0.05)
            if not stamp:
                raise RuntimeError(f"无法确认 {name} 进程，请检查 {log.name}。")
            write(STATE / f"{name}.identity", stamp)
            write(STATE / f"{name}.pid", str(proc.pid))
            deadline = time.monotonic() + 45
            if name == "worker":
                time.sleep(1)
            while proc.poll() is None:
                if name == "worker" or live(host, port):
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"API 存活检查超时，请检查 {log.name}。")
                time.sleep(0.2)
            else:
                raise RuntimeError(f"{name} 启动失败，请检查 {log.name}。")
        except BaseException:
            if proc.poll() is None:
                if os.name == "nt" and running(name) == proc.pid:
                    request_stop(name, proc.pid)
                else:
                    proc.terminate()
                proc.wait(timeout=90)
            raise


def start(action):
    if action == "update":
        pull()
    cfg = config()
    previous = [name for name in SERVICES if running(name)]
    old = STATE / CURRENT.read_text() if CURRENT.exists() else None
    if old and old not in (STATE / "site-a", STATE / "site-b"):
        raise RuntimeError("运行版本记录异常，请检查 var/native/current。")
    host, port = cfg["LULLOMI_HTTP_HOST"], int(cfg["LULLOMI_HTTP_PORT"])
    listener = json.loads(LISTENER.read_text()) if "api" in previous else None
    if listener != [host, port]:
        try:
            with socket.socket() as probe:
                option = socket.SO_EXCLUSIVEADDRUSE if os.name == "nt" else socket.SO_REUSEADDR
                probe.setsockopt(socket.SOL_SOCKET, option, 1)
                probe.bind((host, 0 if listener and listener[1] == port else port))
                probe.listen()
        except OSError as exc:
            raise RuntimeError(f"无法绑定 {host}:{port}，请检查监听地址或端口占用。") from exc
    release = prepare(old)
    env = app_environment(cfg)
    if (
        action != "restart"
        and len(previous) == len(SERVICES)
        and release == old
        and listener == [host, port]
        and live(host, port)
    ):
        print(f"Lullomi 已运行 http://{host}:{port}")
        return
    stop_apps()
    try:
        launch(release, env, host, port, SERVICES)
        write(LISTENER, json.dumps([host, port]))
        write(CURRENT, release.name)
    except BaseException:
        stop_apps()
        raise
    print(f"Lullomi 原生服务已启动 http://{host}:{port}")


def main(action):
    os.umask(0o077)
    LOGS.mkdir(parents=True, exist_ok=True)
    with (STATE / "control.lock").open("a") as lock:
        try:
            if os.name == "nt":
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError):
            raise RuntimeError("另一个启停操作正在进行。") from None
        if action == "stop":
            stop_apps()
            print("Lullomi 原生服务已停止，数据已保留。")
        elif action in ("start", "restart", "update"):
            start(action)
        else:
            raise RuntimeError("未知命令。")


if __name__ == "__main__":
    try:
        if os.name == "nt" and sys.argv[1] == "--interrupt":
            interrupt_windows(sys.argv[2], int(sys.argv[3]))
        else:
            main(sys.argv[1])
    except sp.CalledProcessError as exc:
        raise SystemExit(
            f"Lullomi：{Path(exc.cmd[0]).name} 执行失败，请检查上方错误或 {LOGS}。"
        ) from None
    except (RuntimeError, OSError, sp.TimeoutExpired) as exc:
        raise SystemExit(f"Lullomi：{exc}") from None
    except (ValueError, KeyError, TypeError):
        raise SystemExit(
            "Lullomi：本地配置或密钥格式无效，请检查 config.conf 和 keys.json。"
        ) from None
