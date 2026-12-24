import os
from ipaddress import ip_address
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

env = os.environ
SECRET_KEY = env.get("LULLOMI_SECRET", "")
if len(SECRET_KEY) < 40:
    raise ImproperlyConfigured("LULLOMI_SECRET 需要至少 40 位随机值")


def auth_limit(name: str, default: int) -> int:
    try:
        value = int(env.get(name, default))
        if 1 <= value <= 2**31 - 1:
            return value
    except ValueError:
        pass
    raise ImproperlyConfigured(f"{name} 需要正整数，最大为 2147483647")


REGISTER_LIMIT = auth_limit("LULLOMI_REGISTER_LIMIT", 5)
LOGIN_LIMIT = auth_limit("LULLOMI_LOGIN_LIMIT", 10)
try:
    REAL_IP_PROXIES = {
        str(ip_address(value.strip()))
        for value in env.get("LULLOMI_REAL_IP_PROXIES", "").split(",")
        if value.strip()
    }
except ValueError:
    raise ImproperlyConfigured("LULLOMI_REAL_IP_PROXIES 需要逗号分隔的代理 IP 地址") from None
ALLOWED_HOSTS = env.get("LULLOMI_HOSTS", "localhost,127.0.0.1").split(",")
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "domains",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "common.web.RequestContext",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "common.web.ApiCsrf",
]
ROOT_URLCONF = "config.urls"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env.get("PGDATABASE", "lullomi"),
        "HOST": env.get("PGHOST", "localhost"),
        "USER": env.get("PGUSER", "lullomi"),
        "PASSWORD": env.get("PGPASSWORD", ""),
        "PORT": env.get("PGPORT", "5432"),
        "OPTIONS": {"options": "-c search_path=public,lullomi", "connect_timeout": 4},
    }
}
AUTH_USER_MODEL = "domains.Account"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "zh-hans"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE = env.get("LULLOMI_SECURE", "1") != "0"
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_AGE = 1209600
CSRF_FAILURE_VIEW = "common.web.csrf_failure"
FILES = Path(env.get("LULLOMI_FILES", "var")).resolve()
WEB_ROOT = Path(env["LULLOMI_WEB_ROOT"]).resolve() if env.get("LULLOMI_WEB_ROOT") else None
MODEL_ENDPOINTS = tuple(filter(None, env.get("LULLOMI_PRIVATE_ENDPOINTS", "").split(",")))
MODEL_KEY = env.get("LULLOMI_MODEL_KEY", "")
EMAIL_HOST = env.get("EMAIL_HOST", "")
EMAIL_PORT = int(env.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = env.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env.get("EMAIL_HOST_PASSWORD", "")
DEFAULT_FROM_EMAIL = env.get("DEFAULT_FROM_EMAIL", EMAIL_HOST_USER)
DATA_UPLOAD_MAX_MEMORY_SIZE = 32 * 1024**2
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"safe_error": {"()": "common.logs.SafeError"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
        "errors": {"class": "logging.StreamHandler", "filters": ["safe_error"]},
    },
    "loggers": {
        "lullomi.http": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django.security": {"handlers": ["errors"], "level": "WARNING", "propagate": False},
        "django.request": {"handlers": ["errors"], "level": "ERROR", "propagate": False},
        "django.db.backends": {"handlers": ["errors"], "level": "ERROR", "propagate": False},
    },
}
BACKUPS = Path(env["LULLOMI_BACKUPS"]).resolve() if env.get("LULLOMI_BACKUPS") else None
EMAIL_TIMEOUT = 10
if env.get("LULLOMI_TRUST_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
