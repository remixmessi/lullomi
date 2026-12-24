"""在同一测试 PostgreSQL 服务器创建两个随机库，仅回收本次新建的库。"""

import hashlib
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


def command(*args, env=None):
    return subprocess.run(
        args, env=env, capture_output=True, text=True, check=True, timeout=120
    ).stdout.strip()


def setup():
    import django

    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    django.setup()


def seed():
    setup()
    from django.core.files.uploadedfile import SimpleUploadedFile

    from domains.maintenance import backup
    from tests.conftest import Author
    from worker.engine import claim

    a = Author("restore_fixture").book()
    a.call(
        "POST",
        "/resources/upload",
        {"file": SimpleUploadedFile("fixture.txt", "合成附件".encode())},
        upload=True,
    )
    profile = a.call(
        "POST",
        "/connections",
        {"name": "模拟", "model_name": "fixture", "endpoint": "https://example.invalid/v1"},
        201,
    )["model_profile_id"]
    a.call("PATCH", a.p, {"external_allowed": True})
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "潮声入夜。"}, etag=d["etag"])
    a.call("POST", a.c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"])
    for _ in range(2):
        a.call(
            "POST",
            a.b + "/tasks",
            {
                "chapter_id": a.ch,
                "instruction": "仅供恢复测试",
                "model_profile_id": profile,
                "base_revision_id": d["revision_id"],
                "kind": "generate_chapter",
            },
            202,
        )
    assert claim() is not None
    key = backup(daily=True)
    assert key and not backup(daily=True)
    print(key)


def validate():
    setup()
    from django.contrib.sessions.models import Session
    from django.test import Client

    from domains import models as m
    from domains.files import read
    from tests.conftest import Author
    from worker.engine import tick

    assert not Session.objects.exists()
    assert not m.DataPolicy.objects.filter(external_allowed=True).exists()
    assert not m.ModelConnection.objects.exclude(authorized_version=None).exists()
    assert sorted(m.Task.objects.values_list("status", flat=True)) == ["paused", "uncertain"]
    assert not tick() and not m.ModelCall.objects.exists()
    assert read(m.FileObject.objects.get()) == "合成附件".encode()
    a = Author.__new__(Author)
    a.client = Client(enforce_csrf_checks=True)
    a.call("GET", "/auth/csrf")
    a.call("POST", "/auth/login", {"username": "restore_fixture", "password": "Lullomi-demo-2026!"})
    p = a.call("GET", "/projects")["items"][0]
    b = "/projects/" + p["id"] + "/branches/" + p["main_branch_id"]
    c = b + "/chapters/" + a.call("GET", b + "/chapters")["items"][0]["id"]
    d = a.call("GET", c + "/draft")
    assert d["plain_text"] == "潮声入夜。" and d["revision_id"] == d["final_id"]
    saved = a.call("PUT", c + "/draft", {"plain_text": "恢复后续写"}, etag=d["etag"])
    assert saved["final_id"] == d["final_id"] and saved["revision_id"] != d["revision_id"]


def exercise():
    if not os.environ.get("PGDATABASE", "").startswith("smoke_"):
        raise SystemExit("仅可在专用测试服务器上运行，请指定 smoke_ 开头的 PGDATABASE")
    databases = []
    python = sys.executable
    manage = [python, "manage.py"]
    with TemporaryDirectory() as tmp:
        base = Path(tmp)
        env = os.environ | {
            "LULLOMI_SECRET": secrets.token_hex(48),
            "LULLOMI_HOSTS": "testserver",
            "LULLOMI_SECURE": "0",
            "LULLOMI_BACKUPS": str(base / "backups"),
        }
        try:
            for i in range(2):
                name = "smoke_restore_" + uuid4().hex
                command("createdb", name)
                databases.append(name)
                env.update(PGDATABASE=name, LULLOMI_FILES=str(base / name))
                if i == 0:
                    command(*manage, "migrate", "--noinput", env=env)
                    key = command(python, "-m", "tests.recovery_smoke", "seed", env=env)
                    folder = base / "backups" / key
                    assert (
                        command(*manage, "site_backup", "--verify", str(folder), env=env)
                        == "verified files=1"
                    )
                    continue

                def restore(folder=folder):
                    return command(*manage, "site_backup", "--restore", str(folder), env=env)

                def refuse(reason):
                    try:
                        restore()
                    except subprocess.CalledProcessError as exc:
                        assert reason in exc.stderr, exc.stderr
                    else:
                        raise AssertionError(reason)

                attachment = next((folder / "files").glob("*/*"))
                original = attachment.read_bytes()
                attachment.write_bytes(b"corrupt")
                refuse("file_changed")
                attachment.write_bytes(original)
                # 清单校验通过后让真实 pg_restore 拒绝无效转储，再在同一空库、空卷重试。
                dump = folder / "site.dump"
                manifest = folder / "manifest.json"
                valid_dump, valid_manifest = dump.read_bytes(), manifest.read_bytes()
                dump.write_bytes(b"invalid fixture")
                manifest.write_text(
                    json.dumps(
                        json.loads(valid_manifest)
                        | {"dump": hashlib.sha256(dump.read_bytes()).hexdigest()}
                    )
                )
                refuse("pg_restore")
                target = Path(env["LULLOMI_FILES"])
                assert not target.exists() or not any(target.iterdir())
                dump.write_bytes(valid_dump)
                manifest.write_bytes(valid_manifest)
                assert restore() == "restored files=1"
                refuse("files_not_empty")
                files = env["LULLOMI_FILES"]
                env["LULLOMI_FILES"] = str(base / "second-restore")
                refuse("database_not_empty")
                assert not Path(env["LULLOMI_FILES"]).exists()
                env["LULLOMI_FILES"] = files
                command(python, "-m", "tests.recovery_smoke", "validate", env=env)
                print(
                    "PASS daily backup, pg_restore failure and retry, corrupt and nonempty database/directory refusal, restored attachment, login and save, suspended jobs, no model access"
                )
        finally:
            for db in databases:
                command("dropdb", db)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        exercise()
    else:
        assert os.environ["PGDATABASE"].startswith("smoke_restore_")
        {"seed": seed, "validate": validate}[sys.argv[1]]()
