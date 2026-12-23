import os
import secrets
import tempfile

os.environ["LULLOMI_SECRET"] = secrets.token_hex(48)
from .settings import *

_tmp = tempfile.TemporaryDirectory()
FILES = Path(_tmp.name)
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
BACKUPS = None
MODEL_KEY = ""
MODEL_ENDPOINTS = ()
