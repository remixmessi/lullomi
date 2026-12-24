import json
from datetime import timedelta

import pytest
from django.utils.timezone import now

from common.db import SYSTEM, Problem, actor, change, one
from domains import models as m
from domains.maintenance import check_bundle, checksum, rotate_backups, schedule


def bundle(folder):
    folder.mkdir(exist_ok=True)
    (folder / "site.dump").write_bytes(b"synthetic fixture")
    (folder / "files").mkdir()
    doc = folder / "files" / "sample"
    doc.write_bytes(b"synthetic attachment")
    info = {
        "version": 1,
        "dump": checksum(folder / "site.dump"),
        "files": {"sample": checksum(doc)},
    }
    (folder / "manifest.json").write_text(json.dumps(info))
    return info


@pytest.mark.parametrize(
    "bad", ["missing", "truncated", "shape", "dump", "attachment", "link", "files_link"]
)
def test_corrupt_backup(tmp_path, bad):
    folder = tmp_path / "bundle"
    info = bundle(folder)
    assert check_bundle(folder) == info
    manifest = folder / "manifest.json"
    if bad == "missing":
        manifest.unlink()
    elif bad == "truncated":
        manifest.write_text("{")
    elif bad == "shape":
        manifest.write_text(json.dumps(info | {"files": []}))
    elif bad == "dump":
        (folder / "site.dump").unlink()
    elif bad == "attachment":
        (folder / "files" / "sample").unlink()
    else:
        item = folder / ("site.dump" if bad == "link" else "files")
        target = tmp_path / "outside"
        item.rename(target)
        item.symlink_to(target)
    with pytest.raises(Problem, match="invalid_backup|unsafe_path|file_changed"):
        check_bundle(folder)


@pytest.mark.django_db(transaction=True)
def test_rotation_real_directories(tmp_path, settings, monkeypatch):
    from django.db import transaction

    from domains import maintenance

    settings.BACKUPS = tmp_path
    dirs = []
    with actor(SYSTEM):
        change(one(m.SitePolicy), retention={"daily": 1, "weekly": 1, "monthly": 1})
        for age, auto in [(0, True), (50, True), (51, False), (52, True)]:
            job = schedule()
            folder = tmp_path / job.storage_key
            info = bundle(folder)
            change(
                job,
                checksum=info["dump"],
                verified_at=now() - timedelta(days=age),
                entries=[{"status": "verified", "automatic": auto}],
            )
            dirs.append(folder)
    (dirs[-1] / "unmanaged").write_text("preserve")
    with transaction.atomic():
        rotate_backups(tmp_path)
        assert dirs[1].is_dir()
        transaction.set_rollback(True)
    assert not m.BackupManifest.objects.filter(is_deleted=True).exists()
    with monkeypatch.context() as patched:

        def fail(*args, **kwargs):
            raise PermissionError

        patched.setattr(maintenance.shutil, "rmtree", fail)
        rotate_backups(tmp_path)
    assert m.BackupManifest.objects.get(is_deleted=True).entries[0]["status"] == "cleanup_pending"
    rotate_backups(tmp_path)
    assert not list(tmp_path.glob(".retired-*"))
    assert [d.exists() for d in dirs] == [True, False, True, True]
    assert m.BackupManifest.objects.get(is_deleted=True).storage_key == dirs[1].name


def test_backup_busy_fails_command(monkeypatch):
    from django.core.management import CommandError, call_command

    monkeypatch.setattr("domains.management.commands.site_backup.backup", lambda: None)
    with pytest.raises(CommandError, match="backup_busy"):
        call_command("site_backup")


def test_backup_schedule_policy(author, settings, tmp_path):
    path = "/admin/policy"
    settings.FILES = tmp_path / "files"
    settings.BACKUPS = None
    author.call("PATCH", path, {"backup_time_utc": "04:05"}, 403)
    with actor(author.id):
        change(one(m.Account, id=author.id), is_staff=True)
    initial = author.call("GET", path)
    assert initial["backup_time_utc"] == "00:00" and not initial["backup_configured"]
    for folder in (None, settings.FILES, settings.FILES / "backup", tmp_path):
        settings.BACKUPS = folder
        assert not author.call("GET", path)["backup_configured"]
        author.call("POST", "/admin/backups", {}, 503)
    assert not m.BackupManifest.objects.exists()
    settings.BACKUPS = tmp_path / "private"
    for value in ("4:00", "24:00", "00:60", "23:59:00", "08:00Z"):
        author.call("PATCH", path, {"backup_time_utc": value}, 422)
    saved = author.call("PATCH", path, {"backup_time_utc": "04:05"})
    assert saved["backup_configured"] and saved["backup_time_utc"] == "04:05"
    assert saved["retention"] == initial["retention"] and str(tmp_path) not in str(saved)
    counts = {"daily": 20, "weekly": 10, "monthly": 4}
    author.call("PATCH", path, {"retention": counts})
    current = author.call("GET", path)
    assert current["backup_time_utc"] == "04:05" and current["retention"] == counts
    preview = author.call("POST", "/me/deletion/preview", {})
    assert preview["backup_retention"] == counts


@pytest.mark.django_db(transaction=True)
def test_backup_time_gate_and_manual_queue(author, monkeypatch, settings, tmp_path):
    from datetime import UTC, datetime
    from pathlib import Path

    from domains import maintenance

    settings.FILES = tmp_path / "files"
    settings.BACKUPS = tmp_path / "copies"
    clock = datetime(2026, 12, 21, 4, 4, tzinfo=UTC)
    monkeypatch.setattr(maintenance, "now", lambda: clock)
    calls = []

    def dump(args, **kwargs):
        calls.append(clock)
        Path(args[args.index("--file") + 1]).write_bytes(b"test")

    monkeypatch.setattr(maintenance.subprocess, "run", dump)
    with actor(author.id):
        change(one(m.Account, id=author.id), is_staff=True)
    author.call("PATCH", "/admin/policy", {"backup_time_utc": "04:05"})
    assert maintenance.backup(daily=True) is None and not calls
    manual = author.call("POST", "/admin/backups", {}, key="before-due")
    assert author.call("POST", "/admin/backups", {}, key="before-due") == manual
    assert maintenance.backup(daily=True) and len(calls) == 1
    assert not one(m.BackupManifest, id=manual["id"]).entries[0]["automatic"]
    clock += timedelta(minutes=1)
    assert maintenance.backup(daily=True) and len(calls) == 2
    clock += timedelta(hours=2)
    assert maintenance.backup(daily=True) is None and len(calls) == 2
    clock += timedelta(days=1)
    assert maintenance.backup(daily=True) and len(calls) == 3


@pytest.mark.parametrize("failure", ["purge", "purge_agents", "expire_files", "retry_backups"])
def test_maintenance_independent(failure, settings, monkeypatch, tmp_path):
    from domains.management.commands import worker

    settings.BACKUPS = tmp_path
    calls = []

    def run(name, daily=False):
        calls.append((name, daily))
        if name == failure:
            raise OSError("synthetic")

    from functools import partial

    for name in ("purge", "purge_agents", "expire_files", "retry_backups", "backup"):
        monkeypatch.setattr(worker, name, partial(run, name))
    worker.maintain()
    assert calls == [
        ("purge", False),
        ("purge_agents", False),
        ("expire_files", False),
        ("retry_backups", False),
        ("backup", True),
    ]


@pytest.mark.django_db(transaction=True)
def test_expiry_rollback_and_retry(author, monkeypatch, settings):
    from django.db import transaction

    from domains.files import store
    from domains.maintenance import expire_files

    with actor(author.id):
        obj = store(author.id, b"test", expiry=now() - timedelta(seconds=1))
    path = settings.FILES / obj.storage_key
    with transaction.atomic():
        expire_files()
        assert path.is_file()
        transaction.set_rollback(True)
    assert path.is_file() and one(m.FileObject, pk=obj.id)

    def fail(*args, **kwargs):
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(type(path), "unlink", fail)
        expire_files()
    assert path.is_file() and m.FileObject.objects.get(pk=obj.id).is_deleted
    expire_files()
    assert not path.exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("next_day", [False, True])
def test_retry_retired_before_backup(tmp_path, settings, monkeypatch, next_day):
    from domains import maintenance
    from domains.management.commands.worker import maintain

    settings.BACKUPS = tmp_path
    stamp = now()
    with actor(SYSTEM):
        change(one(m.SitePolicy), retention={"daily": 1, "weekly": 1, "monthly": 1})
        for age in (0, 50):
            job = schedule()
            info = bundle(tmp_path / job.storage_key)
            change(
                job,
                checksum=info["dump"],
                verified_at=stamp - timedelta(days=age),
                entries=[{"status": "verified", "automatic": True}],
            )

    def deny(*args, **kw):
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(maintenance.shutil, "rmtree", deny)
        rotate_backups(tmp_path)
    retired = tmp_path / (".retired-" + job.id.hex)
    assert retired.is_dir()
    attempts = []

    def no_space(*args, **kw):
        attempts.append(retired.exists())
        raise OSError(28, "no space")

    monkeypatch.setattr(maintenance.subprocess, "run", no_space)
    monkeypatch.setattr(maintenance, "now", lambda: stamp + timedelta(days=int(next_day)))
    maintain()
    assert attempts == ([False] if next_day else [])
    assert not retired.exists()
    job.refresh_from_db()
    assert job.entries == [{"status": "expired"}]


@pytest.mark.django_db(transaction=True)
def test_cleanup_queue_advances_on_failure(author, settings, monkeypatch):
    from pathlib import Path

    from domains.files import store
    from domains.management.commands.worker import maintain

    paths = []
    with actor(author.id):
        for n in range(101):
            obj = store(author.id, str(n).encode())
            change(obj, is_deleted=True, status="cleanup_pending")
            paths.append((settings.FILES / obj.storage_key).resolve())
    unlink = Path.unlink
    attempts = []

    def blocked(path, *args, **kwargs):
        attempts.append(path)
        if path in paths[:-1]:
            raise PermissionError
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", blocked)
        maintain()
        assert paths[-1].exists() and len(attempts) == 100
        maintain()
        assert not paths[-1].exists() and len(attempts) <= 200
        assert all(path.exists() for path in paths[:-1])
    maintain()
    assert not any(path.exists() for path in paths)
    assert m.FileObject.objects.filter(status="expired").count() == 101
