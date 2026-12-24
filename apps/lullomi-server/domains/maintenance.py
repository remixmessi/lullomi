"""一致性快照导出与离线恢复。备份目录仅由部署者访问。"""

import hashlib
import json
import logging
import re
import shutil
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.contrib.sessions.models import Session
from django.db import DatabaseError, connection, transaction
from django.db.models import Exists, OuterRef, Q
from django.utils.timezone import now

from common.db import SYSTEM, Problem, active, actor, add, change, encode, require

from . import models as m

PREVIEW_TTL = timedelta(hours=24)


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def safe(root, key):
    path = (root / key).resolve()
    require(path == root.resolve() / key and ".." not in Path(key).parts, 422, "unsafe_path")
    require(path.is_relative_to(root.resolve()) and path != root.resolve(), 422, "unsafe_path")
    return path


def check_bundle(folder):
    try:
        require(not folder.is_symlink(), 422, "unsafe_path")
        meta = safe(folder, "manifest.json")
        dump = safe(folder, "site.dump")
        files = safe(folder, "files")
        require(meta.is_file() and dump.is_file(), 422, "invalid_backup")
        manifest = json.loads(meta.read_text(encoding="utf-8"))
        require(
            isinstance(manifest, dict)
            and type(manifest.get("version")) is int
            and manifest["version"] == 1
            and isinstance(manifest.get("files"), dict)
            and checksum(dump) == manifest.get("dump"),
            422,
            "invalid_backup",
        )
        for key, value in manifest["files"].items():
            require(not Path(key).is_absolute() and str(Path(key)) == key, 422, "unsafe_path")
            attachment = safe(files, key)
            require(attachment.is_file() and checksum(attachment) == value, 422, "file_changed")
        return manifest
    except (ValueError, OSError, RuntimeError, RecursionError) as exc:
        raise Problem(422, "invalid_backup") from exc


def backup_configured():
    root = settings.BACKUPS
    return bool(
        root and not root.is_relative_to(settings.FILES) and not settings.FILES.is_relative_to(root)
    )


def retention_counts(policy):
    return {key: policy[key] for key in ("daily", "weekly", "monthly") if key in policy}


def schedule():
    require(backup_configured(), 503, "backup_not_configured")
    return add(
        m.BackupManifest,
        owner_id=SYSTEM,
        scope="site",
        storage_key=now().strftime("%Y%m%d-") + uuid4().hex,
        schema_version=1,
        checksum="",
        entries=[{"status": "queued"}],
    )


def retained_backups(dates, policy, at):
    # 每个自然日、ISO 周、自然月各取最近一次成功副本，三组取并集。
    kept = set()
    buckets = set()
    for stamp in sorted(dates, reverse=True):
        days = (at.date() - stamp.date()).days
        weeks = (
            (at.date() - timedelta(days=at.weekday()))
            - (stamp.date() - timedelta(days=stamp.weekday()))
        ).days // 7
        months = (at.year - stamp.year) * 12 + at.month - stamp.month
        for key, n, default in [("daily", days, 14), ("weekly", weeks, 8), ("monthly", months, 6)]:
            if n < policy.get(key, default) and (key, n) not in buckets:
                kept.add(stamp)
                buckets.add((key, n))
    return kept


def rotation_candidate(path, job):
    manifest = check_bundle(path)
    require(manifest["dump"] == job.checksum, 409, "backup_mismatch")
    expected = {"site.dump", "manifest.json"} | {"files/" + key for key in manifest["files"]}
    return not any(
        p.is_symlink() or (p.is_file() and str(p.relative_to(path)) not in expected)
        for p in path.rglob("*")
    )


def retry_pending(rows):
    for row in rows.order_by("updated_at", "id")[:100]:
        after_commit(row)


def retry_backups():
    retry_pending(
        m.BackupManifest.objects.filter(
            owner_id=SYSTEM, scope="site", is_deleted=True, entries=[{"status": "cleanup_pending"}]
        )
    )


def rotate_backups(root):
    retry_backups()
    jobs = list(
        active(
            m.BackupManifest,
            owner_id=SYSTEM,
            scope="site",
            verified_at__isnull=False,
            entries__contains=[{"automatic": True, "status": "verified"}],
        ).order_by("-verified_at")
    )
    if not jobs:
        return
    retention = active(m.SitePolicy).get().retention
    keep = retained_backups([j.verified_at for j in jobs], retention, now())
    for job in jobs[1:]:
        if job.verified_at in keep or not re.fullmatch(r"[0-9]{8}-[0-9a-f]{32}", job.storage_key):
            continue
        path = safe(root, job.storage_key)
        if path.is_dir() and rotation_candidate(path, job):
            with actor(SYSTEM):
                change(job, is_deleted=True, entries=[{"status": "cleanup_pending"}])
                after_commit(job)


def backup(daily=False):
    root = settings.BACKUPS
    require(backup_configured(), 503, "backup_not_configured")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(782916404)")
        if not cursor.fetchone()[0]:
            return None
        try:
            with actor(SYSTEM):
                jobs = active(m.BackupManifest, scope="site", owner_id=SYSTEM)
                job = jobs.filter(entries=[{"status": "queued"}]).order_by("created_at").first()
                automatic = daily and not job
                if not job:
                    if daily:
                        stamp = now()
                        planned = (
                            active(m.SitePolicy).get().retention.get("backup_time_utc", "00:00")
                        )
                        # 仅限制自动备份，错过时刻可在当日补做。锁内按校验日去重。
                        if (
                            stamp.strftime("%H:%M") < planned
                            or jobs.filter(
                                verified_at__date=stamp.date(),
                                entries__contains=[{"automatic": True, "status": "verified"}],
                            ).exists()
                        ):
                            return None
                    job = schedule()
            try:
                with tempfile.TemporaryDirectory(dir=root) as stage:
                    folder = Path(stage)
                    dump = folder / "site.dump"
                    with transaction.atomic(), connection.cursor() as db:
                        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                        db.execute("SELECT pg_export_snapshot()")
                        token = db.fetchone()[0]
                        files = dict(
                            active(m.FileObject, status="ready").values_list(
                                "storage_key", "checksum"
                            )
                        )
                        subprocess.run(
                            [
                                "pg_dump",
                                "--no-password",
                                "--format=custom",
                                "--snapshot",
                                token,
                                "--file",
                                str(dump),
                                "--dbname",
                                connection.settings_dict["NAME"],
                            ],
                            check=True,
                            timeout=3600,
                        )
                    for key in files:
                        target = safe(folder / "files", key)
                        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        shutil.copyfile(safe(settings.FILES, key), target)
                    info = {"version": 1, "files": files, "dump": checksum(dump)}
                    (folder / "manifest.json").write_text(encode(info))
                    check_bundle(folder)
                    folder.rename(safe(root, job.storage_key))
                with actor(SYSTEM):
                    change(
                        job,
                        checksum=info["dump"],
                        verified_at=now(),
                        entries=[
                            {"status": "verified", "files": len(files), "automatic": automatic}
                        ],
                    )
                if automatic:
                    try:
                        rotate_backups(root)
                    except Exception as exc:  # noqa: BLE001 - 保留已验证的副本并独立报告清理失败
                        logging.getLogger(__name__).warning(
                            "backup rotation failed: %s", type(exc).__name__
                        )
                return job.storage_key
            except Exception:
                with actor(SYSTEM):
                    change(job, entries=[{"status": "failed"}])
                raise
        finally:
            cursor.execute("SELECT pg_advisory_unlock(782916404)")


def restore(folder):
    # 仅接受部署者掌握的可信备份。空库和空卷是硬条件。
    target = settings.FILES
    require(not target.exists() or not any(target.iterdir()), 409, "files_not_empty")
    with connection.cursor() as c:
        c.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')"
        )
        require(c.fetchone()[0] == 0, 409, "database_not_empty")
    manifest = check_bundle(folder)
    # 挂载卷可能与系统临时目录跨设备。先在空卷内准备，pg_restore 失败时整体清理。
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target, prefix=".lullomi-restore-") as staging_name:
        staging = Path(staging_name)
        for key in manifest["files"]:
            dest = safe(staging, key)
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(safe(folder / "files", key), dest)
            require(checksum(dest) == manifest["files"][key], 409, "file_changed")
        subprocess.run(
            [
                "pg_restore",
                "--no-password",
                "--single-transaction",
                "--no-owner",
                "--no-privileges",
                "--exit-on-error",
                "--dbname",
                connection.settings_dict["NAME"],
                str(folder / "site.dump"),
            ],
            check=True,
            timeout=3600,
        )
        require(
            dict(active(m.FileObject, status="ready").values_list("storage_key", "checksum"))
            == manifest["files"],
            409,
            "manifest_mismatch",
        )
        for entry in staging.iterdir():
            entry.replace(safe(target, entry.name))
    with actor(SYSTEM):
        Session.objects.all().delete()
        active(m.DeviceSession, revoked_at=None).update(revoked_at=now())
        active(m.Task, status="queued").update(status="paused", queue_reason="site_restored")
        for model in (m.Task, m.NodeRun, m.ModelCall):
            active(model, status="running").update(status="uncertain")
        active(m.Outbox, processed_at=None).update(processed_at=now())
        active(m.DataPolicy, external_allowed=True).update(external_allowed=False)
        active(m.ModelConnection).update(authorized_version=None)
        active(m.BackupManifest, scope="site", verified_at=None).update(
            entries=[{"status": "archived"}]
        )
    return len(manifest["files"])


def cleanup_pending(model, pk):
    """删除意图先提交。独立事务与备份互斥，文件已不存在时也可完成重试。"""
    row = None
    try:
        with actor(SYSTEM):
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_try_advisory_xact_lock_shared(782916404)")
                if not cursor.fetchone()[0]:
                    return
            row = model.objects.select_for_update(skip_locked=True).filter(pk=pk).first()
            if not row:
                return
            if model is m.FileObject and row.is_deleted and row.status == "cleanup_pending":
                require(Path(row.storage_key).parent == Path(str(row.owner_id)), 422, "unsafe_path")
                safe(settings.FILES, row.storage_key).unlink(missing_ok=True)
                change(row, status="expired")
            elif (
                model is m.BackupManifest
                and row.is_deleted
                and row.scope == "site"
                and row.owner_id == SYSTEM
                and row.entries == [{"status": "cleanup_pending"}]
            ):
                require(
                    backup_configured() and re.fullmatch(r"[0-9]{8}-[0-9a-f]{32}", row.storage_key),
                    422,
                    "unsafe_path",
                )
                path = safe(settings.BACKUPS, row.storage_key)
                retired = safe(settings.BACKUPS, ".retired-" + row.id.hex)
                # 先整体移入专用目录。中途失败仅重试该目录，不要求残缺副本再次通过校验。
                if path.exists():
                    require(
                        not retired.exists() and rotation_candidate(path, row),
                        409,
                        "backup_mismatch",
                    )
                    path.rename(retired)
                if retired.exists():
                    shutil.rmtree(retired)
                change(row, entries=[{"status": "expired"}])
            elif (
                model is m.DeletionRequest
                and row.status == "revoked"
                and row.impact == {"cleanup_pending": True}
            ):
                require(
                    m.Account.objects.filter(
                        pk=row.owner_id, account_kind="author", is_deleted=True
                    ).exists(),
                    409,
                    "not_revoked",
                )
                directory = safe(settings.FILES, str(row.owner_id))
                if directory.exists():
                    shutil.rmtree(directory)
                change(row, status="purged", purged_at=now(), impact={})
    except (OSError, Problem) as exc:
        logging.getLogger(__name__).warning(
            "cleanup pending id=%s error=%s", pk, type(exc).__name__
        )
        # 删除事务已回滚。仅推进本次尝试的版本，避免前 100 条长期占满队列。
        if row is not None:
            with actor(SYSTEM):
                model.objects.filter(pk=pk, lock_version=row.lock_version).update(updated_at=now())


def after_commit(row):
    transaction.on_commit(lambda: cleanup_pending(type(row), row.id), robust=True)


def retire_file(obj):
    change(obj, is_deleted=True, status="cleanup_pending")
    after_commit(obj)


def preview_referenced(obj):
    base = {"owner_id": obj.owner_id, "file_id": obj.id}
    return (
        m.ImportJob.objects.filter(**base, status="completed").exists()
        or m.Project.objects.filter(owner_id=obj.owner_id, cover_id=obj.id).exists()
        or any(
            model.objects.filter(**base).exists()
            for model in (m.Asset, m.StudyVersion, m.ExportJob)
        )
    )


def agent_purge_requests(uid):
    # 只有作者确认后的不可变审计记录可以授权清理。偏好、导入包不作为依据。
    return active(
        m.AuditEvent,
        actor_id=uid,
        created_by=uid,
        action="agent_purge",
        target_kind="agent",
        target_id__isnull=False,
        outcome="success",
    )


def purge_agents():
    """清理已确认彻底删除的智能体。每个定义独立提交，失败后下轮可重试。"""
    confirmed = agent_purge_requests(OuterRef("owner_id")).filter(target_id=OuterRef("id"))
    # 确认后即使作品进入回收站，维护任务仍可按原归属完成清理。
    owned_projects = m.Project.objects.filter(owner_id=OuterRef("owner_id")).values("id")
    pending = (
        m.AgentDefinition.objects.filter(
            is_deleted=True, owner_id__in=active(m.Account, account_kind="author").values("id")
        )
        .filter(Q(project_id=None) | Q(project_id__in=owned_projects))
        .filter(Exists(confirmed))
        .values_list("owner_id", "id", "project_id")[:50]
    )
    cleaned = False
    for uid, key, pid in pending:
        try:
            if _purge_agent(uid, key, pid):
                cleaned = True
        except DatabaseError as exc:
            logging.getLogger(__name__).warning(
                "agent cleanup pending id=%s error=%s", key, type(exc).__name__
            )
    return cleaned


def _purge_agent(uid, key, pid):
    with actor(SYSTEM):
        # 沿用作者确认时的加锁顺序，先锁作品，再锁作者。
        if (
            pid
            and not m.Project.objects.filter(owner_id=uid, pk=pid)
            .select_for_update(skip_locked=True)
            .exists()
        ):
            return False
        if (
            not active(m.Account, pk=uid, account_kind="author")
            .select_for_update(skip_locked=True)
            .exists()
        ):
            return False
        receipt = agent_purge_requests(uid).filter(target_id=key).first()
        if not receipt:
            return False
        head = (
            m.AgentDefinition.objects.select_for_update()
            .filter(
                pk=key,
                owner_id=uid,
                project_id=pid,
                is_deleted=True,
                is_enabled=False,
                updated_at__lte=receipt.created_at,
            )
            .first()
        )
        if not head:
            return False
        versions = m.AgentVersion.objects.filter(owner_id=uid, definition_id=key)
        rows = list(versions.select_for_update().only("project_id", "updated_at"))
        if not rows or any(r.project_id != pid or r.updated_at > receipt.created_at for r in rows):
            return False
        # 保留流程定义、技能、任务快照与候选，只清理指向这些版本的关系行。
        for model in (m.FlowBinding, m.SkillGrant):
            model.objects.filter(owner_id=uid, agent_version_id__in=[r.id for r in rows]).delete()
        versions.delete()
        head.delete()
        return True


def purge():
    """只清理已完成注销确认的作者。根据真实外键计算子表优先顺序。"""
    from graphlib import TopologicalSorter

    from django.apps import apps

    pending = active(m.DeletionRequest, status="revoked", impact={"cleanup_pending": True})
    retry_pending(pending)
    models = {
        model._meta.db_table: model
        for model in apps.get_app_config("domains").get_models()
        if hasattr(model, "owner_id") and model != m.DeletionRequest
    }
    with actor(SYSTEM):
        req = (
            active(
                m.DeletionRequest,
                status="revoked",
                confirmed_at__isnull=False,
                revoked_at__isnull=False,
            )
            .exclude(impact={"cleanup_pending": True})
            .select_for_update(skip_locked=True)
            .first()
        )
        if not req:
            return False
        uid = req.owner_id
        require(
            m.Account.objects.filter(id=uid, account_kind="author", is_deleted=True)
            .select_for_update()
            .exists(),
            409,
            "not_revoked",
        )
        if m.ModelCall.objects.filter(
            owner_id=uid, status="running", updated_at__gt=now() - timedelta(minutes=5)
        ).exists():
            return False
        m.Branch.objects.filter(owner_id=uid, fork_revision_id__isnull=False).update(
            fork_revision_id=None
        )
        graph = TopologicalSorter()
        for table in models:
            graph.add(table)
        with connection.cursor() as cursor:
            cursor.execute("""SELECT source.relname,target.relname FROM pg_constraint c
               JOIN pg_class source ON source.oid=c.conrelid JOIN pg_class target ON target.oid=c.confrelid
               WHERE c.contype='f' AND c.connamespace='lullomi'::regnamespace AND NOT c.condeferrable AND c.conrelid<>c.confrelid""")
            for child, parent in cursor.fetchall():
                if (child, parent) == ("branch", "revision"):
                    continue
                if child in models and parent in models:
                    graph.add(parent, child)
        m.PublicResource.objects.filter(
            submission_id__in=m.Submission.objects.filter(owner_id=uid).values("id")
        ).delete()
        for table in graph.static_order():
            models[table].objects.filter(owner_id=uid).delete()
        m.DeletionRequest.objects.filter(owner_id=uid).exclude(id=req.id).delete()
        change(req, impact={"cleanup_pending": True})
        after_commit(req)
        return True


def expire_files():
    pending = m.FileObject.objects.filter(is_deleted=True, status="cleanup_pending")
    retry_pending(pending)
    # 旧版预览没有 expires_at。已提交或有其他业务引用的原件永不按预览清理。
    at = now()
    legacy = active(m.ImportJob, status="preview", created_at__lte=at - PREVIEW_TTL).values(
        "file_id"
    )
    due = Q(expires_at__lte=at) | Q(expires_at=None, id__in=legacy)
    files = active(m.FileObject).filter(due)
    for pk in files.order_by("created_at").values_list("id", flat=True)[:100]:
        with actor(SYSTEM):
            obj = files.filter(id=pk).select_for_update(skip_locked=True).first()
            if not obj:
                continue
            imports = active(m.ImportJob, owner_id=obj.owner_id, file_id=obj.id)
            if imports.exists():
                if (
                    imports.filter(status="preview", created_at__gt=at - PREVIEW_TTL).exists()
                    and obj.expires_at is None
                ):
                    continue
                imports.filter(status="preview").update(status="expired")
                if preview_referenced(obj):
                    if obj.expires_at:
                        change(obj, expires_at=None)
                    continue
            retire_file(obj)
